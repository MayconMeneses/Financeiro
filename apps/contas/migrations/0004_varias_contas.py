"""Prepara o banco para várias contas.

- excluir_conta só aceita a conta do próprio pedido.
- ultimo_evento diz se algo mudou no sistema sem mostrar os eventos das outras contas.
- Em uma instalação que já tem a sua única conta, ela passa a administrar o sistema.
"""

from importlib import import_module

from django.db import migrations

ANTIGA = import_module("apps.contas.migrations.0002_excluir_conta").CRIAR

CONFERIR = """
    IF alvo IS DISTINCT FROM nullif(current_setting('fin.usuario', true), '')::bigint THEN
        RAISE EXCEPTION 'só o titular exclui a própria conta';
    END IF;
"""
INICIO = "BEGIN\n"
SEM_CONTA = "     WHERE usuario_id IS NULL AND endereco_ip IS NOT NULL;"
# Com outras contas em uso, o endereço de quem errou a senha ainda serve para protegê-las.
SEM_CONTA_NOVA = """     WHERE usuario_id IS NULL AND endereco_ip IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM public.usuario WHERE id <> alvo);"""


def _nova() -> str:
    for trecho in (INICIO, SEM_CONTA):
        if ANTIGA.count(trecho) != 1:
            raise RuntimeError("A função excluir_conta mudou. Reveja esta migração.")
    return ANTIGA.replace(INICIO, INICIO + CONFERIR).replace(SEM_CONTA, SEM_CONTA_NOVA)


ULTIMO_EVENTO = """
CREATE OR REPLACE FUNCTION public.ultimo_evento() RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT coalesce(max(id), 0) FROM public.auditoria_evento
$$;
REVOKE ALL ON FUNCTION public.ultimo_evento() FROM PUBLIC;
"""
ADMINISTRADOR = """
UPDATE usuario SET administrador = true WHERE (SELECT count(*) FROM usuario) = 1
"""


class Migration(migrations.Migration):
    dependencies = [("contas", "0003_convite_e_administrador"), ("auditoria", "0001_initial")]
    operations = [
        migrations.RunSQL(_nova(), ANTIGA),
        migrations.RunSQL(ULTIMO_EVENTO, "DROP FUNCTION IF EXISTS public.ultimo_evento()"),
        migrations.RunSQL(ADMINISTRADOR, migrations.RunSQL.noop),
    ]
