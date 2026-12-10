-- The selected size determines eligibility. Only full-match five-leg coupons
-- filter the allowed outcomes against the published score before ranking.

CREATE OR REPLACE FUNCTION football.coupon_candidates(p_choices text[], p_size integer)
 RETURNS TABLE(match_id text, prediction_id bigint, day date, league text, kickoff timestamp with time zone, market text, selection text, prob numeric)
 LANGUAGE sql
 STABLE
 SET search_path TO ''
AS $function$
 with policy as (
   select p_size=5 and not exists (
     select from unnest(p_choices) as choice(value)
     where split_part(choice.value,':',1) not in ('result','over_2_5','btts','total_goals')
   ) as score_only
 )
 select m.match_id,p.id,(m.kickoff at time zone 'Europe/Istanbul')::date,l.name,m.kickoff,b.market,b.selection,b.prob
 from football.fact_match m join football.dim_league l on l.id=m.league_id
 join football.feed_state s on s.id=1 and m.feed_at=s.generated_at
 join football.fact_prediction p on p.match_id=m.match_id and p.generated_at=s.generated_at and p.model_version=s.model_version
 cross join policy
 cross join lateral (select regexp_match(p.predicted_score, '^([0-9]{1,2})-([0-9]{1,2})$') as goals) score
 cross join lateral (select score.goals[1]::integer as h, score.goals[2]::integer as a) g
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
 and (not policy.score_only or (g.h is not null and g.a is not null and v.selection =
   case v.market
     when 'result' then case when g.h>g.a then '1' when g.h<g.a then '2' else 'X' end
     when 'over_2_5' then case when g.h+g.a>=3 then 'yes' else 'no' end
     when 'btts' then case when g.h>0 and g.a>0 then 'yes' else 'no' end
     when 'total_goals' then case when g.h+g.a<=1 then '0-1' when g.h+g.a<=3 then '2-3'
                                 when g.h+g.a<=5 then '4-5' else '6+' end
   end))
 order by v.prob desc,v.market,v.selection limit 1
 ) b
 where l.is_active and m.status='pending' and m.kickoff>statement_timestamp() and p.generated_at<m.kickoff
$function$;

revoke execute on function football.coupon_candidates(text[],integer) from public, anon, authenticated, service_role;

CREATE OR REPLACE FUNCTION football.coupon_candidates(p_choices text[])
 RETURNS TABLE(match_id text, prediction_id bigint, day date, league text, kickoff timestamp with time zone, market text, selection text, prob numeric)
 LANGUAGE sql
 STABLE
 SET search_path TO ''
AS $function$
 select * from football.coupon_candidates(p_choices,10)
$function$;

CREATE OR REPLACE FUNCTION football.coupon_options_filtered(p_choices text[], p_size integer)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare result jsonb;
begin
 if auth.uid() is null then raise exception 'Authentication required'; end if;
 if p_size is null or p_size not in (5,10) then raise exception 'Maç sayısı 5 veya 10 olmalı.'; end if;
 select coalesce(jsonb_agg(jsonb_build_object('day',t.day,'league',t.league,'count',t.n) order by t.day,t.league),'[]'::jsonb) into result
 from (select day,league,count(*) n from football.coupon_candidates(p_choices,p_size) group by day,league) t;
 return result;
end; $function$;

CREATE OR REPLACE FUNCTION football.create_coupon_filtered(p_day date, p_league text, p_choices text[], p_size integer)
 RETURNS uuid
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare uid uuid:=auth.uid(); cid uuid; n int;
begin
 if uid is null then raise exception 'Authentication required'; end if;
 if p_size is null or p_size not in (5,10) then raise exception 'Maç sayısı 5 veya 10 olmalı.'; end if;
 if p_day is null or p_day<(now() at time zone 'Europe/Istanbul')::date then raise exception 'Invalid date'; end if;
 if coalesce(cardinality(p_choices),0)=0 or cardinality(p_choices)>15 or exists(select 1 from unnest(p_choices) c where c is null or c not in ('result:1','result:X','result:2','over_2_5:yes','over_2_5:no','first_half_btts:yes','first_half_btts:no','second_half_btts:yes','second_half_btts:no','btts:yes','btts:no','total_goals:0-1','total_goals:2-3','total_goals:4-5','total_goals:6+')) then raise exception 'Invalid selection'; end if;
 perform pg_catalog.pg_advisory_xact_lock(50781232);
 insert into football.fact_coupon(user_id,match_date,league_filter) values(uid,p_day,nullif(p_league,'')) returning id into cid;
 insert into football.fact_coupon_detail(coupon_id,prediction_id,match_id,market,selection,probability)
 select cid,c.prediction_id,c.match_id,c.market,c.selection,c.prob from football.coupon_candidates(p_choices,p_size) c
 where c.day=p_day and (nullif(p_league,'') is null or c.league=p_league) and c.kickoff>clock_timestamp()
 order by c.prob desc,c.kickoff,c.match_id limit p_size;
 get diagnostics n=row_count;
 if n<>p_size then raise exception 'Seçilen filtrelerde % maç için yeterli uygun tahmin yok.', p_size; end if;
 return cid;
end; $function$;

CREATE OR REPLACE FUNCTION public.football_coupon_options_filtered(p_choices text[], p_size integer)
 RETURNS jsonb
 LANGUAGE sql
 SET search_path TO ''
AS $function$select football.coupon_options_filtered(p_choices,p_size)$function$;

CREATE OR REPLACE FUNCTION public.football_create_coupon_filtered(p_day date, p_league text, p_choices text[], p_size integer)
 RETURNS uuid
 LANGUAGE sql
 SET search_path TO ''
AS $function$select football.create_coupon_filtered(p_day,p_league,p_choices,p_size)$function$;

revoke execute on function football.coupon_options_filtered(text[],integer),
    football.create_coupon_filtered(date,text,text[],integer),
    public.football_coupon_options_filtered(text[],integer),
    public.football_create_coupon_filtered(date,text,text[],integer)
    from public, anon, service_role;

grant execute on function football.coupon_options_filtered(text[],integer),
    football.create_coupon_filtered(date,text,text[],integer),
    public.football_coupon_options_filtered(text[],integer),
    public.football_create_coupon_filtered(date,text,text[],integer)
    to authenticated;

notify pgrst, 'reload schema';
