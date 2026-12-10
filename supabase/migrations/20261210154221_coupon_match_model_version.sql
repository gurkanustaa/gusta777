-- Record the exact model used for each new selection. Existing coupons can
-- read the version through their original prediction foreign key.
set local lock_timeout = '5s';
select pg_catalog.pg_advisory_xact_lock(50781232);

alter table football.fact_prediction add column source_model_version text;
alter table football.fact_coupon_detail add column model_version text;

create function football.freeze_coupon_model_version()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    select coalesce(p.source_model_version, p.model_version)
    into strict new.model_version
    from football.fact_prediction p
    where p.id = new.prediction_id and p.match_id = new.match_id;
    return new;
end;
$$;

revoke execute on function football.freeze_coupon_model_version() from public, anon, authenticated;

create trigger freeze_coupon_model_version
before insert on football.fact_coupon_detail
for each row execute function football.freeze_coupon_model_version();

-- The bulletin model key continues to identify the active snapshot.
-- The source version records the exact model of this fixture in that snapshot.
CREATE OR REPLACE FUNCTION public.football_import(p_generated_at timestamp with time zone, p_model text, p_rows jsonb)
 RETURNS integer
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
declare r jsonb; mid text; fid bigint; l bigint; h bigint; a bigint; k timestamptz; st text; ft text; ht text; n integer:=0; probs jsonb;
begin
 perform pg_catalog.pg_advisory_xact_lock(50781232);
 if exists(select 1 from football.feed_state where id=1 and generated_at>p_generated_at) then return 0; end if;
 if pg_catalog.jsonb_typeof(p_rows)<>'array' or pg_catalog.jsonb_array_length(p_rows)>10000 or p_generated_at>now()+interval '5 minutes' then raise exception 'Invalid feed'; end if;
 for r in select value from pg_catalog.jsonb_array_elements(p_rows) loop
  fid:=nullif(r->>'api_fixture_id','')::bigint; k:=(r->>'kickoff')::timestamptz;
  st:=coalesce(r->'settlement'->>'status','pending');
  if st not in ('pending','finished','void') then st:='pending'; end if;
  ft:=r->'settlement'->>'score'; ht:=r->'settlement'->>'half_score';
  if st='finished' and (ft is null or ft !~ '^[0-9]{1,2}-[0-9]{1,2}$') then st:='pending'; end if;
  if ht is not null and (ht !~ '^[0-9]{1,2}-[0-9]{1,2}$' or st<>'finished') then ht:=null; end if;
  if st='finished' and ht is not null and (split_part(ht,'-',1)::int>split_part(ft,'-',1)::int or split_part(ht,'-',2)::int>split_part(ft,'-',2)::int) then ht:=null; end if;
  insert into football.dim_league(name,is_active,api_league_id) values(r->>'league',coalesce((r->>'scope_active')::boolean,false),nullif(r->>'api_league_id','')::bigint) on conflict(name) do update set is_active=football.dim_league.is_active or excluded.is_active,api_league_id=coalesce(excluded.api_league_id,football.dim_league.api_league_id) returning id into l;
  insert into football.dim_team(name) values(r->>'home_team') on conflict(name) do update set name=excluded.name returning id into h;
  insert into football.dim_team(name) values(r->>'away_team') on conflict(name) do update set name=excluded.name returning id into a;
  if h=a then continue; end if;
  select match_id into mid from football.fact_match where (fid is not null and api_fixture_id=fid) or match_id=r->>'match_id' order by (api_fixture_id=fid) desc nulls last limit 1;
  mid:=coalesce(mid,r->>'match_id');
  insert into football.fact_match(match_id,api_fixture_id,league_id,home_team_id,away_team_id,kickoff,status,home_goals,away_goals,home_ht,away_ht,feed_at)
  values(mid,fid,l,h,a,k,st,case when st='finished' then split_part(ft,'-',1)::int end,case when st='finished' then split_part(ft,'-',2)::int end,case when st='finished' and ht is not null then split_part(ht,'-',1)::int end,case when st='finished' and ht is not null then split_part(ht,'-',2)::int end,case when r->>'upcoming'='true' then p_generated_at end)
  on conflict(match_id) do update set api_fixture_id=coalesce(football.fact_match.api_fixture_id,excluded.api_fixture_id),
    league_id=case when r->>'scope_active'='true' then excluded.league_id else football.fact_match.league_id end,
    kickoff=case when football.fact_match.status='pending' then excluded.kickoff else football.fact_match.kickoff end,
    status=case when excluded.status='pending' then football.fact_match.status else excluded.status end,
    home_goals=case when excluded.status='finished' then excluded.home_goals else football.fact_match.home_goals end,
    away_goals=case when excluded.status='finished' then excluded.away_goals else football.fact_match.away_goals end,
    home_ht=case when excluded.status='finished' then excluded.home_ht else football.fact_match.home_ht end,
    away_ht=case when excluded.status='finished' then excluded.away_ht else football.fact_match.away_ht end,
    feed_at=excluded.feed_at,updated_at=now();
  if r->>'upcoming'='true' and k>p_generated_at and r->>'model_status'='ready' then
   probs:=jsonb_strip_nulls(jsonb_build_object('home_win',r->'home_win','draw',r->'draw','away_win',r->'away_win','over_2_5',r->'over_2_5','first_half_btts',r->'first_half_btts','second_half_btts',r->'second_half_btts','btts',r->'btts','total_goals',r->'total_goals','expected_total_goals',r->'expected_total_goals'));
   insert into football.fact_prediction(match_id,generated_at,model_version,source_model_version,probabilities,predicted_score) values(mid,p_generated_at,p_model,coalesce(nullif(r->>'model_version',''),p_model),probs,r->>'predicted_score') on conflict do nothing;
  end if;
  n:=n+1;
 end loop;
 insert into football.feed_state values(1,p_generated_at,p_model) on conflict(id) do update set generated_at=excluded.generated_at,model_version=excluded.model_version;
 insert into football.etl_log(status,finished_at,rows_loaded,message) values('success',now(),n,'site.json snapshot');
 return n;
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
 select c.created_at,jsonb_build_object('id',c.id,'created_at',c.created_at,'match_date',c.match_date,'league_filter',c.league_filter,'details',coalesce((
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
