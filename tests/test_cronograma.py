"""O cronograma pelo chat, pela ponte até a API de verdade."""

from fastmcp import Client

from app.mcp_server.server import mcp
from tests.test_mcp import _quem_esta_pedindo


async def test_simula_grava_e_ajusta_uma_turma(db, mundo, api_java, monkeypatch):
    _quem_esta_pedindo(monkeypatch, mundo)

    async with Client(mcp) as cliente:
        async def chamar(nome, **dados):
            return (await cliente.call_tool(nome, dados)).structured_content

        horario = dict(turma="Extensivo 2027", dia="segunda", inicio="09:00", fim="11:30",
                       primeira_aula="2090-01-02", ultima_aula="2090-11-30", recebe_videoaula=False)
        simulado = await chamar("definir_horario_da_turma", **horario)
        antes = await chamar("ver_cronograma")
        await chamar("definir_horario_da_turma", **horario, gravar=True)
        semanas = [{"semana": "2090-02-08", "modulos": ["K01 - Estequiometria"]}]
        quadro = await chamar("definir_cronograma", semanas=semanas, gravar=True)
        agenda = (await chamar("listar_agenda"))["result"]
        await chamar("editar_evento", evento=str(agenda[0]["evento_id"]), inicio="2090-02-09T14:00", fim="2090-02-09T16:30")
        ajustado = await chamar("ver_cronograma")
        await chamar("desfazer_ajuste_da_turma", turma="Extensivo 2027", semana="2090-02-08", gravar=True)
        depois = await chamar("ver_cronograma")

    def aula(q):
        return q["semanas"][0]["assuntos"][0]["aulas"][0]

    assert simulado["gravado"] is False and antes["horarios"] == []
    assert aula(quadro)["inicio_em"].startswith("2090-02-06T09:00")
    assert agenda[0]["origem"] == "CRONOGRAMA"
    assert aula(ajustado)["situacao"] == "AJUSTADA"
    assert aula(depois) == aula(quadro)
