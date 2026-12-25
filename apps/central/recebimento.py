"""Pedidos do painel central: cadastro e exclusão assinados, e aviso de que há algo novo."""

import hashlib
import hmac
import json
import re
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import Http404, HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.central import rotina, servicos
from apps.central.models import PedidoCentral
from apps.contas.models import normalizar_email
from apps.contas.servicos import EmailEmUso

TOLERANCIA = 60  # segundos de diferença entre os relógios
GUARDAR = timedelta(minutes=10)
POR_MINUTO = 10
TAMANHO_MAXIMO = 10_000
NUMERO = re.compile(r"[0-9a-f]{32}")
CHAVE = re.compile(r"rk_live_[0-9a-f]{64}")


def assinar(momento: str, numero: str, corpo: bytes) -> str:
    texto = f"{momento}\n{numero}\n".encode() + corpo
    return hmac.new(settings.CENTRAL_SEGREDO.encode(), texto, hashlib.sha256).hexdigest()


def _autentico(request) -> bool:
    momento = request.headers.get("X-Central-Timestamp", "")
    numero = request.headers.get("X-Central-Nonce", "")
    recebida = request.headers.get("X-Central-Signature", "")
    if not (re.fullmatch(r"[0-9]{1,12}", momento) and NUMERO.fullmatch(numero)):
        return False
    if abs(timezone.now().timestamp() - int(momento)) > TOLERANCIA:
        return False
    if not constant_time_compare(assinar(momento, numero, request.body), recebida):
        return False
    PedidoCentral.objects.filter(recebido_em__lt=timezone.now() - GUARDAR).delete()
    # Gravar é a própria conferência: de dois pedidos iguais ao mesmo tempo, só um entra.
    novo = PedidoCentral(numero=numero)
    PedidoCentral.objects.bulk_create([novo], ignore_conflicts=True)
    return PedidoCentral.objects.filter(numero=numero, recebido_em=novo.recebido_em).exists()


def _so_com_ligacao(view):
    @csrf_exempt
    @login_not_required
    @require_POST
    @wraps(view)
    def conferida(request, *args, **kwargs):
        if not settings.CENTRAL_LIGADA:
            raise Http404
        return view(request, *args, **kwargs)

    return conferida


def _texto(valor: object) -> str:
    if not isinstance(valor, str):
        raise ValueError
    return valor


def _recusa(request) -> HttpResponse | None:
    if len(request.body) > TAMANHO_MAXIMO or not _autentico(request):
        return HttpResponse(status=401)
    minuto = timezone.now() - timedelta(minutes=1)
    if PedidoCentral.objects.filter(recebido_em__gte=minuto).count() > POR_MINUTO:
        return HttpResponse(status=429)
    return None


def _dados(corpo: bytes, acao: str) -> tuple[int, dict]:
    dados = json.loads(corpo)
    # A assinatura não cobre o endereço: a ação vai dentro do corpo.
    if not isinstance(dados, dict) or dados.get("action") != acao:
        raise ValueError
    cliente = dados.get("clientId")
    if type(cliente) is not int or not 0 < cliente < 2**53:
        raise ValueError
    return cliente, dados


def _ler(corpo: bytes) -> tuple[int, str, str, str]:
    cliente, dados = _dados(corpo, "create-account")
    nome, email, chave = (_texto(dados.get(c)) for c in ("name", "email", "apiKey"))
    if not CHAVE.fullmatch(chave):
        raise ValueError
    nome, email = nome.strip(), normalizar_email(email)
    if not 0 < len(nome) <= 80 or not nome.isprintable() or len(email) > 254:
        raise ValueError
    validate_email(email)
    return cliente, nome, email, chave


@_so_com_ligacao
def cadastrar(request):
    if recusa := _recusa(request):
        return recusa
    try:
        cliente, nome, email, chave = _ler(request.body)
    except ValueError, ValidationError:
        return JsonResponse({"message": "Dados inválidos."}, status=422)
    try:
        ligacao, codigo, nova = servicos.cadastrar(cliente, nome, email, chave)
    except EmailEmUso:
        return JsonResponse(
            {"code": "email_taken", "message": "Já existe uma conta com este e-mail."}, status=409
        )
    criada = ligacao.conta.criado_em if ligacao.conta_id else None
    resposta = JsonResponse(
        {
            "accountId": ligacao.pk,
            "activationToken": codigo,
            "accessCreatedAt": int(criada.timestamp() * 1000) if criada else None,
        },
        status=201 if nova else 200,
    )
    resposta["Cache-Control"] = "no-store"
    return resposta


@_so_com_ligacao
def excluir(request):
    """Repetir é seguro: "deleted" vem falso quando já não havia nada deste cliente."""
    if recusa := _recusa(request):
        return recusa
    try:
        cliente, _ = _dados(request.body, "delete-account")
    except ValueError:
        return JsonResponse({"message": "Dados inválidos."}, status=422)
    try:
        havia = servicos.excluir(cliente)
    except servicos.ContaProtegida:
        return JsonResponse({"code": "protected"}, status=409)
    return JsonResponse({"deleted": havia})


@_so_com_ligacao
def atualizar(request):
    """Não traz dado nenhum: só antecipa a próxima busca."""
    rotina.antecipar()
    return HttpResponse(status=202)
