"""Função que apaga uma conta inteira.

O papel da aplicação não pode apagar o histórico financeiro nem a auditoria. Em vez de dar essa
permissão, esta função do dono do banco faz uma única coisa: excluir tudo de um usuário.
"""

from django.db import migrations

CRIAR = """
CREATE OR REPLACE FUNCTION public.excluir_conta(alvo bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    tabela text;
BEGIN
    -- Espera gravações em andamento desta conta e impede novas.
    PERFORM 1 FROM public.usuario WHERE id = alvo FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'conta inexistente';
    END IF;
    FOR tabela IN
        SELECT c.relname FROM pg_class c
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'usuario_id'
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
          AND NOT a.attisdropped AND c.relname <> 'auditoria_evento'
    LOOP
        EXECUTE format('DELETE FROM public.%I WHERE usuario_id = $1', tabela) USING alvo;
    END LOOP;
    UPDATE public.auditoria_evento
       SET usuario_id = NULL, objeto_id = '', antes = NULL, depois = NULL,
           endereco_ip = NULL, requisicao = ''
     WHERE usuario_id = alvo;
    -- Tentativas com e-mail errado não têm conta, mas guardam o endereço de quem tentou.
    UPDATE public.auditoria_evento SET endereco_ip = NULL
     WHERE usuario_id IS NULL AND endereco_ip IS NOT NULL;
    DELETE FROM public.usuario WHERE id = alvo;
    SET CONSTRAINTS ALL IMMEDIATE;
END
$$;
REVOKE ALL ON FUNCTION public.excluir_conta(bigint) FROM PUBLIC;
"""


class Migration(migrations.Migration):
    dependencies = [("contas", "0001_initial"), ("auditoria", "0001_initial")]
    operations = [
        migrations.RunSQL(CRIAR, "DROP FUNCTION IF EXISTS public.excluir_conta(bigint)")
    ]
