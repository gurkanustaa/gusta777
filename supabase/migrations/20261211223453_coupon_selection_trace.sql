-- Keep the user's selected configuration and the rule used at creation.
alter table football.fact_coupon
  add column requested_size integer,
  add column requested_choices text[],
  add column selection_rule text,
  add constraint coupon_selection_trace_valid check (
    num_nonnulls(requested_size,requested_choices,selection_rule)=0 or
    (num_nonnulls(requested_size,requested_choices,selection_rule)=3
      and requested_size in (5,10)
      and cardinality(requested_choices) between 1 and 15
      and selection_rule in ('highest_probability','score_agreement'))
  );

create function football.coupon_selection_rule(p_choices text[], p_size integer)
returns text language sql immutable set search_path = ''
as $$
  select case when p_size=5 and cardinality(p_choices)>0 and not exists (
    select from unnest(p_choices) as choice(value)
    where split_part(choice.value,':',1) not in ('result','over_2_5','btts','total_goals')
  ) then 'score_agreement' else 'highest_probability' end
$$;

create function football.score_market_selection(p_score text, p_market text)
returns text language sql immutable strict set search_path = ''
as $$
  select case
    when h is null or a is null then null
    when p_market='result' then case when h>a then '1' when h<a then '2' else 'X' end
    when p_market='over_2_5' then case when h+a>=3 then 'yes' else 'no' end
    when p_market='btts' then case when h>0 and a>0 then 'yes' else 'no' end
    when p_market='total_goals' then case when h+a<=1 then '0-1' when h+a<=3 then '2-3'
                                      when h+a<=5 then '4-5' else '6+' end
  end
  from (select goals[1]::integer as h,goals[2]::integer as a
        from (select regexp_match(p_score,'^([0-9]{1,2})-([0-9]{1,2})$') as goals) s) parsed
$$;

revoke execute on function football.coupon_selection_rule(text[],integer),
  football.score_market_selection(text,text) from public, anon, authenticated, service_role;

CREATE OR REPLACE FUNCTION football.coupon_candidates(p_choices text[], p_size integer)
 RETURNS TABLE(match_id text, prediction_id bigint, day date, league text, kickoff timestamp with time zone, market text, selection text, prob numeric)
 LANGUAGE sql
 STABLE
 SET search_path TO ''
AS $function$
 select m.match_id,p.id,(m.kickoff at time zone 'Europe/Istanbul')::date,l.name,m.kickoff,b.market,b.selection,b.prob
 from football.fact_match m join football.dim_league l on l.id=m.league_id
 join football.feed_state s on s.id=1 and m.feed_at=s.generated_at
 join football.fact_prediction p on p.match_id=m.match_id and p.generated_at=s.generated_at and p.model_version=s.model_version
 cross join lateral (
 select v.market,v.selection,v.prob from (values
 ('result','1',(p.probabilities->>'home_win')::numeric),
 ('result','X',(p.probabilities->>'draw')::numeric),
 ('result','2',(p.probabilities->>'away_win')::numeric),
 ('over_2_5','yes',(p.probabilities->>'over_2_5')::numeric),
 ('over_2_5','no',1-(p.probabilities->>'over_2_5')::numeric),
 ('first_half_btts','yes',(p.probabilities->>'first_half_btts')::numeric),
 ('first_half_btts','no',1-(p.probabilities->>'first_half_btts')::numeric),
 ('second_half_btts','yes',(p.probabilities->>'second_half_btts')::numeric),
 ('second_half_btts','no',1-(p.probabilities->>'second_half_btts')::numeric),
 ('btts','yes',(p.probabilities->>'btts')::numeric),
 ('btts','no',1-(p.probabilities->>'btts')::numeric),
 ('total_goals','0-1',(p.probabilities->'total_goals'->>'0-1')::numeric),
 ('total_goals','2-3',(p.probabilities->'total_goals'->>'2-3')::numeric),
 ('total_goals','4-5',(p.probabilities->'total_goals'->>'4-5')::numeric),
 ('total_goals','6+',(p.probabilities->'total_goals'->>'6+')::numeric)
 ) v(market,selection,prob) where v.prob between 0 and 1 and (v.market||':'||v.selection)=any(p_choices)
 and (
   football.coupon_selection_rule(p_choices,p_size) <> 'score_agreement'
   or v.selection=football.score_market_selection(p.predicted_score,v.market)
 )
 order by v.prob desc,v.market,v.selection limit 1
 ) b
 where l.is_active and m.status='pending' and m.kickoff>statement_timestamp() and p.generated_at<m.kickoff
$function$;

CREATE OR REPLACE FUNCTION football.create_coupon_filtered(p_day date, p_league text, p_choices text[], p_size integer)
 RETURNS uuid
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare uid uuid:=auth.uid(); cid uuid; n int; coupon_rule text;
begin
 if uid is null then raise exception 'Authentication required'; end if;
 if p_size is null or p_size not in (5,10) then raise exception 'Maç sayısı 5 veya 10 olmalı.'; end if;
 if p_day is null or p_day<(now() at time zone 'Europe/Istanbul')::date then raise exception 'Invalid date'; end if;
 if coalesce(cardinality(p_choices),0)=0 or cardinality(p_choices)>15 or exists(select 1 from unnest(p_choices) c where c is null or c not in ('result:1','result:X','result:2','over_2_5:yes','over_2_5:no','first_half_btts:yes','first_half_btts:no','second_half_btts:yes','second_half_btts:no','btts:yes','btts:no','total_goals:0-1','total_goals:2-3','total_goals:4-5','total_goals:6+')) then raise exception 'Invalid selection'; end if;
 perform pg_catalog.pg_advisory_xact_lock(50781232);
 coupon_rule:=football.coupon_selection_rule(p_choices,p_size);
 insert into football.fact_coupon(user_id,match_date,league_filter,requested_size,requested_choices,selection_rule)
 values(uid,p_day,nullif(p_league,''),p_size,p_choices,coupon_rule)
 returning id into cid;
 insert into football.fact_coupon_detail(coupon_id,prediction_id,match_id,market,selection,probability)
 select cid,c.prediction_id,c.match_id,c.market,c.selection,c.prob from football.coupon_candidates(p_choices,p_size) c
 where c.day=p_day and (nullif(p_league,'') is null or c.league=p_league) and c.kickoff>clock_timestamp()
 order by c.prob desc,c.kickoff,c.match_id limit p_size;
 get diagnostics n=row_count;
 if n<>p_size then raise exception 'Seçilen filtrelerde % maç için yeterli uygun tahmin yok.', p_size; end if;
 if coupon_rule='score_agreement' and exists (
   select from football.fact_coupon_detail d join football.fact_prediction p on p.id=d.prediction_id
   where d.coupon_id=cid and d.selection is distinct from football.score_market_selection(p.predicted_score,d.market)
 ) then
   raise exception 'Kupon seçimlerinden biri tahmini skorla uyumlu değil.';
 end if;
 return cid;
end; $function$;

CREATE OR REPLACE FUNCTION football.list_coupons()
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare owner_id uuid:=auth.uid(); output jsonb;
begin
 if owner_id is null then raise exception 'Authentication required'; end if;
 select coalesce(jsonb_agg(obj order by created_at desc),'[]'::jsonb) into output from (
 select c.created_at,jsonb_build_object('id',c.id,'created_at',c.created_at,'match_date',c.match_date,'league_filter',c.league_filter,
 'requested_size',c.requested_size,'requested_choices',c.requested_choices,'selection_rule',c.selection_rule,
 'details',coalesce((
 select jsonb_agg(jsonb_build_object('match_id',d.match_id,'league',l.name,'home_team',h.name,'away_team',a.name,'kickoff',m.kickoff,'market',d.market,'selection',d.selection,'probability',d.probability,'generated_at',p.generated_at,'model_version',coalesce(d.model_version,p.source_model_version,p.model_version),'score',case when m.status='finished' then m.home_goals||'-'||m.away_goals end,'half_score',case when m.status='finished' and m.home_ht is not null and m.away_ht is not null then m.home_ht||'-'||m.away_ht end,'state',
 case when m.status='void' then 'void' when m.status<>'finished' then 'pending'
 when d.market in ('first_half_btts','second_half_btts') and (m.home_ht is null or m.away_ht is null) then 'unavailable'
 when d.selection=case d.market when 'result' then case when m.home_goals>m.away_goals then '1' when m.home_goals<m.away_goals then '2' else 'X' end
 when 'btts' then case when m.home_goals>0 and m.away_goals>0 then 'yes' else 'no' end
 when 'total_goals' then case when m.home_goals+m.away_goals<=1 then '0-1' when m.home_goals+m.away_goals<=3 then '2-3' when m.home_goals+m.away_goals<=5 then '4-5' else '6+' end
 when 'over_2_5' then case when m.home_goals+m.away_goals>=3 then 'yes' else 'no' end
 when 'first_half_btts' then case when m.home_ht>0 and m.away_ht>0 then 'yes' else 'no' end
 when 'second_half_btts' then case when m.home_goals>m.home_ht and m.away_goals>m.away_ht then 'yes' else 'no' end end then 'correct' else 'wrong' end
 ) order by d.probability desc,m.kickoff)
 from football.fact_coupon_detail d join football.fact_prediction p on p.id=d.prediction_id join football.fact_match m on m.match_id=d.match_id join football.dim_league l on l.id=m.league_id join football.dim_team h on h.id=m.home_team_id join football.dim_team a on a.id=m.away_team_id where d.coupon_id=c.id
 ),'[]'::jsonb)) obj
 from football.fact_coupon c where c.user_id=owner_id order by c.created_at desc limit 100
 ) t;
 return output;
end; $function$;

notify pgrst, 'reload schema';
