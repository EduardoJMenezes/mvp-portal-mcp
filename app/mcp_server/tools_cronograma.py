"""O cronograma integrado pelo chat: o horário de cada turma e o assunto de cada semana.

Uma lista só de assuntos vale para todas as turmas do extensivo; o que muda de uma
para outra é o dia e a hora. A API gera daí os eventos da agenda de cada turma e
libera o conteúdo na hora da aula dela. Tudo que grava simula primeiro.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from app.mcp_server.api import comando
from app.mcp_server.server import mcp
from app.mcp_server.tools import SOMENTE_LEITURA
from app.mcp_server.tools_estrutura import ALTERA

_GRAVAR = Field(description="false (padrão) só mostra como ficaria; true grava, depois do ok do professor")


class Semana(BaseModel):
    semana: str = Field(description="Qualquer dia da semana, ex.: '2027-01-25'; vale de segunda a domingo")
    modulos: list[str] | None = Field(default=None, description="Os módulos da semana, na ordem, ex.: ['K01', 'K02']")
    titulo: str | None = Field(default=None, description="Aula sem módulo, ex.: 'Revisão'")


@mcp.tool(name="ver_cronograma", annotations=SOMENTE_LEITURA)
def ver_cronograma() -> dict:
    """O cronograma do curso: `horarios` por turma e `semanas` com os assuntos e a aula de cada turma.

    `escondidos` são os módulos que os alunos dessas turmas ainda não veem porque
    nenhuma semana os traz. `avisos` são coisas a conferir com o professor. Nas
    aulas, AJUSTADA é outro horário só naquela turma e SEM_AULA é a turma sem aula
    naquela semana (feriado).
    """
    return comando("ver_cronograma")


@mcp.tool(name="definir_horario_da_turma", annotations=ALTERA)
def definir_horario_da_turma(
    turma: Annotated[str, Field(description="Nome da turma, ex.: 'Q1'")],
    dia: Annotated[str | None, Field(description="Dia da semana da aula, ex.: 'segunda'")] = None,
    inicio: Annotated[str | None, Field(description="Hora em que começa, Brasília, ex.: '09:00'")] = None,
    fim: Annotated[str | None, Field(description="Hora em que termina, ex.: '11:30'")] = None,
    primeira_aula: Annotated[str | None, Field(description="Início do período de aulas, ex.: '2027-01-25'")] = None,
    ultima_aula: Annotated[str | None, Field(description="Fim do período de aulas, ex.: '2027-11-30'")] = None,
    recebe_videoaula: Annotated[
        bool | None,
        Field(description="true: turma online, vê videoaula e questões; false: presencial, só as questões"),
    ] = None,
    tirar: Annotated[bool, Field(description="true tira a turma do cronograma (dispensa os outros campos)")] = False,
    gravar: Annotated[bool, _GRAVAR] = False,
) -> dict:
    """Define o horário semanal fixo de uma turma, uma vez no ano, e com ele a põe no cronograma.

    **Chame primeiro sem `gravar`, mostre ao professor no chat o que muda (os
    avisos e os módulos que ficam escondidos) e só grave com o ok dele.** Pergunte se a turma é
    online ou presencial: não deduza. Turma no cronograma só vê o módulo que tem
    semana marcada, a partir da hora da aula dela. Aula que já aconteceu não muda.

    Com `tirar`, os eventos gerados somem e todo o conteúdo da turma volta a
    aparecer de uma vez, videoaulas incluídas: avise o professor.
    """
    return comando(
        "definir_horario_da_turma", turma=turma, dia=dia, inicio=inicio, fim=fim, primeira_aula=primeira_aula,
        ultima_aula=ultima_aula, recebe_videoaula=recebe_videoaula, tirar=tirar, gravar=gravar,
    )


@mcp.tool(name="definir_cronograma", annotations=ALTERA)
def definir_cronograma(
    semanas: Annotated[list[Semana], Field(description="Só as semanas que mudam; as outras ficam como estão")],
    gravar: Annotated[bool, _GRAVAR] = False,
) -> dict:
    """Diz o assunto de cada semana, de uma vez para todas as turmas do cronograma.

    **Chame primeiro sem `gravar`, mostre ao professor no chat a lista de
    semanas e assuntos e só grave com o ok dele.** Cada semana enviada troca o conteúdo
    inteiro dela; sem módulos e sem título, ela fica sem aula (recesso, Carnaval).
    O módulo passa a ser das turmas do cronograma, se ainda não era. Módulo em duas
    semanas seguidas abre na primeira.

    Serve para a foto do calendário e para trocar a ordem dos assuntos. Para
    empurrar o curso uma semana, envie todas as semanas a partir dali. Feriado ou
    reposição de **uma** turma não é aqui: ache o evento dela em listar_agenda e use
    editar_evento (outro horário) ou remover_evento (sem aula; as questões abrem
    assim mesmo). Aviso de recesso na agenda do aluno se cria com criar_eventos.
    """
    return comando(
        "definir_cronograma", semanas=[s.model_dump(exclude_none=True) for s in semanas], gravar=gravar,
    )


@mcp.tool(name="desfazer_ajuste_da_turma", annotations=ALTERA)
def desfazer_ajuste_da_turma(
    turma: Annotated[str, Field(description="Nome da turma, ex.: 'Q1'")],
    semana: Annotated[str, Field(description="Qualquer dia da semana do ajuste, ex.: '2027-02-08'")],
    gravar: Annotated[bool, _GRAVAR] = False,
) -> dict:
    """Devolve a turma ao horário normal numa semana em que ela tinha outro horário ou estava sem aula.

    **Chame primeiro sem `gravar`, mostre ao professor no chat como fica e só
    grave com o ok dele.**
    """
    return comando("desfazer_ajuste_da_turma", turma=turma, semana=semana, gravar=gravar)
