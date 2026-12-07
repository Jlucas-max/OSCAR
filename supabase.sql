-- Implante de Ouro: banco de votos (Supabase > SQL Editor > New query > colar tudo > Run)
-- ANTES DE RODAR: troque TROQUE-ESTA-SENHA (linha do admin, mais abaixo) por uma senha só sua.

create extension if not exists pgcrypto with schema extensions;

create table if not exists eleitores(
  chave text primary key,          -- nome normalizado (sem acento, minúsculo)
  nome text not null,
  senha text not null,             -- só o hash
  admin boolean not null default false);
create table if not exists votos(
  chave text primary key references eleitores(chave) on delete cascade,  -- 1 voto por pessoa
  b jsonb not null,
  me int not null,
  em timestamptz not null default now());
create table if not exists estado(
  id int primary key default 1 check (id = 1),
  config jsonb,
  resultado jsonb);
insert into estado(id) values (1) on conflict do nothing;

-- ninguém lê nem escreve direto nas tabelas: só pelas funções abaixo
alter table eleitores enable row level security;
alter table votos enable row level security;
alter table estado enable row level security;

create or replace function norm(t text) returns text language sql immutable as $$
  select regexp_replace(translate(lower(trim(coalesce(t, ''))),
    'áàâãäéèêëíìîïóòôõöúùûüç', 'aaaaaeeeeiiiiooooouuuuc'), '\s+', ' ', 'g') $$;

insert into eleitores(chave, nome, senha)
select norm(n), n, extensions.crypt('12345678', extensions.gen_salt('bf'))
from unnest(array['Igor','Jota','Arthur','Rafael','Leonardo','João','Luiz','Jhonatan',
                  'CasaGrandi','Matheus J','Samanta','Joice','Letícia','Beatriz']) n
on conflict (chave) do nothing;

insert into eleitores(chave, nome, senha, admin)
values ('admin', 'admin', extensions.crypt('TROQUE-ESTA-SENHA', extensions.gen_salt('bf')), true)
on conflict (chave) do update set senha = excluded.senha, admin = true;

create or replace function _auth(p_nome text, p_senha text, p_admin boolean)
returns eleitores language plpgsql stable security definer set search_path = public, extensions as $$
declare e eleitores;
begin
  select * into e from eleitores where chave = norm(p_nome) and senha = extensions.crypt(coalesce(p_senha, ''), senha);
  if not found then raise exception 'login_invalido'; end if;
  if p_admin and not e.admin then raise exception 'so_admin'; end if;
  return e;
end $$;
revoke execute on function _auth(text, text, boolean) from public, anon, authenticated;

create or replace function estado_publico() returns json
language sql stable security definer set search_path = public as $$
  select json_build_object('config', config, 'resultado', resultado) from estado where id = 1 $$;

create or replace function entrar(p_nome text, p_senha text) returns json
language plpgsql security definer set search_path = public, extensions as $$
declare e eleitores;
begin
  e := _auth(p_nome, p_senha, false);
  return json_build_object('nome', e.nome, 'admin', e.admin,
                           'votou', exists(select 1 from votos where chave = e.chave));
end $$;

create or replace function votar(p_nome text, p_senha text, p_b jsonb) returns json
language plpgsql security definer set search_path = public, extensions as $$
declare e eleitores; s estado; g jsonb; n int; me int := -1; i int; r record; limpo jsonb := '{}';
begin
  e := _auth(p_nome, p_senha, false);
  if e.admin then raise exception 'admin_nao_vota'; end if;
  select * into s from estado where id = 1 for update;
  if s.config is null or s.resultado is not null
     or (s.config->>'at')::bigint <= (extract(epoch from now()) * 1000)::bigint then
    raise exception 'votacao_fechada';
  end if;
  g := coalesce(s.config->'gestores', '[]'); n := jsonb_array_length(g);
  for i in 0 .. n - 1 loop if norm(g->>i) = e.chave then me := i; end if; end loop;  -- gestor não vota em si mesmo
  for r in select key, value from jsonb_each(coalesce(p_b, '{}')) loop
    if r.key ~ '^[a-z]{1,20}$' and r.value::text ~ '^\d{1,2}$'
       and r.value::text::int < n and r.value::text::int <> me then
      limpo := limpo || jsonb_build_object(r.key, r.value::text::int);
    end if;
  end loop;
  insert into votos(chave, b, me) values (e.chave, limpo, me) on conflict (chave) do nothing;
  if not found then raise exception 'ja_votou'; end if;
  return json_build_object('ok', true);
end $$;

create or replace function admin_config(p_nome text, p_senha text, p_config jsonb) returns json
language plpgsql security definer set search_path = public, extensions as $$
begin
  perform _auth(p_nome, p_senha, true);
  update estado set config = p_config where id = 1;
  return json_build_object('ok', true);
end $$;

create or replace function admin_publicar(p_nome text, p_senha text) returns json
language plpgsql security definer set search_path = public, extensions as $$
declare s estado; n int; t jsonb; total int; res jsonb;
begin
  perform _auth(p_nome, p_senha, true);
  select * into s from estado where id = 1 for update;
  n := coalesce(jsonb_array_length(s.config->'gestores'), 0);
  select coalesce(jsonb_object_agg(cat, cnt), '{}') into t from (
    select c.cat, (select jsonb_agg((select count(*) from votos v, jsonb_each_text(v.b) x
                                     where x.key = c.cat and x.value::int = i) order by i)
                   from generate_series(0, n - 1) i) cnt
    from (select distinct key cat from votos, jsonb_each(b)) c) q;
  select count(*) into total from votos;
  res := jsonb_build_object('t', t, 'n', total, 'at', (extract(epoch from now()) * 1000)::bigint);
  update estado set resultado = res where id = 1;
  return res::json;
end $$;

create or replace function admin_reabrir(p_nome text, p_senha text, p_apagar boolean) returns json
language plpgsql security definer set search_path = public, extensions as $$
begin
  perform _auth(p_nome, p_senha, true);
  if p_apagar then delete from votos where true; end if;
  update estado set resultado = null where id = 1;
  return json_build_object('ok', true);
end $$;

create or replace function admin_votos(p_nome text, p_senha text) returns json
language plpgsql stable security definer set search_path = public, extensions as $$
begin
  perform _auth(p_nome, p_senha, true);
  return json_build_object(
    'votaram', coalesce((select json_agg(e.nome order by e.nome) from eleitores e join votos v using (chave)), '[]'),
    'faltam', coalesce((select json_agg(e.nome order by e.nome) from eleitores e
                        where not e.admin and not exists(select 1 from votos v where v.chave = e.chave)), '[]'));
end $$;
