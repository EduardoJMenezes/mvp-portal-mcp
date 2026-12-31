"""Instância do servidor MCP da plataforma.

Fica num módulo só dela para que `tools.py` possa importar `mcp` sem criar
import circular com o `main`.
"""

from __future__ import annotations

import logging
import os

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError, ToolError, ValidationError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

from app.mcp_server.auth import construir_auth

logger = logging.getLogger("plataforma.mcp")

# Só reconectar não basta: nos logs, o claude.ai reconectado faz server/discover
# e continua com a lista velha. Ela só vem de novo com o conector removido e
# adicionado outra vez.
RECONECTAR = (
    "peça ao usuário para remover o conector deste servidor e adicioná-lo de novo "
    "(Configurações › Conectores) e abrir uma conversa nova — só reconectar não "
    "atualiza a lista"
)


class CatalogoDesatualizado(Middleware):
    """Avisa quando o cliente chama o servidor com a lista de ferramentas velha.

    O conector do claude.ai guarda o catálogo de ferramentas de quando foi
    ligado. Depois de um deploy que renomeia uma tool ou muda os parâmetros
    dela, o modelo continua chamando o formato antigo, leva um erro genérico e
    inventa uma explicação — foi o que aconteceu quando `listar_capitulos`
    virou `listar_modulos`. Aqui o erro diz o que existe hoje e o que fazer.

    Os dois casos só nascem neste caminho: `NotFoundError` quando a tool não
    existe, `ValidationError` quando os argumentos não batem com a assinatura.
    O aviso é condicional ("se a sua lista mostra outra coisa") porque o mesmo
    erro também aparece quando o modelo simplesmente erra a chamada.
    """

    async def on_call_tool(self, context, call_next):
        nome = context.message.name
        servidor = context.fastmcp_context.fastmcp
        try:
            return await call_next(context)
        except NotFoundError as e:
            atuais = sorted(t.name for t in await servidor.list_tools(run_middleware=False))
            # ToolError, e não NotFoundError: o handler do protocolo troca o
            # texto de qualquer NotFoundError por um "Unknown tool" fixo.
            raise ToolError(
                f"A ferramenta '{nome}' não existe neste servidor. Se ela aparece na sua "
                f"lista de ferramentas, essa lista está desatualizada: {RECONECTAR}. "
                f"Ferramentas atuais: {', '.join(atuais)}."
            ) from e
        except ValidationError as e:
            tool = await servidor.get_tool(nome)
            parametros = ", ".join((tool.parameters if tool else {}).get("properties", {}))
            raise ValidationError(
                f"Os argumentos não batem com '{nome}', que hoje recebe: {parametros}. Se a "
                f"definição que você tem dela é outra, a sua lista de ferramentas está "
                f"desatualizada: {RECONECTAR}.\n\nDetalhe: {e}",
                log_level=e.log_level,
            ) from e


class RegistroDeChamadas(Middleware):
    """Loga o método de cada mensagem MCP e, numa chamada, o nome da tool.

    O log do uvicorn só mostra "POST /mcp": não dava para saber se o claude.ai
    buscou a lista de ferramentas nem qual tool o modelo escolheu. O agente
    separa o claude.ai do Claude Code. Argumentos ficam de fora — trazem nome
    de aluno.
    """

    async def on_message(self, context, call_next):
        tool = getattr(context.message, "name", "") if context.method == "tools/call" else ""
        agente = get_http_headers().get("user-agent", "-")
        logger.info("mcp %s %s [%s]", context.method, tool, agente)
        return await call_next(context)


# Estas instruções são a camada de bom comportamento — úteis, e insuficientes
# por si só. A garantia de verdade está no backend: publicar exige aprovação
# humana gravada em drafts.aprovado_por_id (ver services/publicacao.py).
#
# Para criar, editar e remover, o preview no chat é a única barreira, por
# decisão do professor: o formulário de confirmação que existia era respondido
# pelo próprio app, sem chegar a ele (ver tools_estrutura.py).
INSTRUCOES = """
Servidor MCP da plataforma educacional. Por aqui um professor ou gerenciador
monta o curso (módulos, sub-módulos e vídeos do Vimeo), cadastra questões,
monta simulados e lê estatísticas.

REGRA QUE NÃO SE NEGOCIA: questão e simulado não chegam aos alunos sem
aprovação explícita do professor.

Montar o curso não pede aprovação. Vídeos e questões que você põe num
sub-módulo (importar_videos_como_itens, importar_pasta_vimeo_como_rascunho,
criar_questoes_como_itens) já saem publicados: faça o que o professor pediu e,
quando terminar, passe a ele o link `conferir_em` — é o módulo no portal, para
ele conferir com a conta de administrador, não um link de aprovação. A linha de
questão sem A-D ou com figura pendente fica em rascunho; acerte-a e chame
publicar_rascunho, que a publica sem pedir confirmação.

Questão e simulado novos nascem como RASCUNHO:
  1. consultar (listar_turmas, listar_modulos, listar_pastas_vimeo, buscar_questoes);
  2. propor (criar_questao_rascunho, criar_simulado_rascunho);
  3. mostrar ao professor o que foi proposto e perguntar;
  4. só então publicar_rascunho.
Questão avulsa (criar_questao_rascunho) é exceção ao passo 4: quem publica é o
professor, no Banco de questões do portal. Passe a ele o link que a tool
devolve (`conferir_em`) e não chame publicar_rascunho.

Simulado novo chega num arquivo do professor — no Vimeo ficam só os vídeos de
resolução. Pedido para importar ou subir um simulado, sem nada anexado no chat,
é o .docx da equipe: chame importar_simulado_docx, que gera um link de envio (o
arquivo não passa pelo chat). Quando o professor avisar que enviou, revise com
revisar_importacao, que mostra as questões e as figuras.

Questões em print (de prova, PDF ou site): peça os prints pelo link de
importar_prints — por ele o servidor fica com a imagem, e cada figura sai
recortada de dentro dela com recortar_figura. Veja com ver_prints, transcreva e
crie cada questão com criar_questao_rascunho: elas ficam em rascunho no Banco
de questões. O que não estiver no print (o gabarito, quase sempre), pergunte
em vez de supor. No fim, liste o link de cada questão para o professor
conferir e publicar. Só monte um simulado (criar_simulado_rascunho, com as
questões novas dentro) se ele disser que os prints são de um simulado.
Print colado direto no chat também se transcreve, mas a figura fica pendente.
A resolução vem da pasta do Vimeo que o professor indicar. O resultado de cada
aluno só sai quando o simulado fecha, e o ranking completo é só do professor.

Questão na aula: a linha de um sub-módulo é um vídeo, um PDF ou uma questão do
acervo. Com criar_questoes_como_itens as questões da apostila viram
linhas ("Q04") que o aluno responde ali — uma vez só, e o gabarito, a resolução
comentada e o vídeo de resolução aparecem logo depois da resposta. Se a apostila
está num .docx, importar_questoes_docx gera o link de envio; em print, peça os
prints (importar_prints), transcreva e crie as linhas. A questão tem de A a D, e
a E quando houver; a de somatória tem itens 01, 02, 04… e a soma como gabarito,
a de verdadeiro ou falso tem itens 1, 2, 3… e a sequência como gabarito ("FVVFF"),
e essas duas só existem em aula, não em simulado. Questão que está em aula pode ir para um simulado, mas avise
o professor: quem respondeu na aula já viu o gabarito.

Questões sem assunto: quem importa um .docx costuma não classificar. Quando o
professor pedir para classificar (ou categorizar) as questões, comece por
listar_questoes_sem_assunto, proponha assunto e sub-assunto de todas numa
tabela, separe o que seria assunto NOVO, e aplique com classificar_questoes
numa chamada só, depois do ok dele. Sem assunto, a questão não entra no
desempenho por assunto do aluno.

Resultado do simulado: a prova fecha sozinha na hora marcada, mas o aluno só
vê o resultado quando o professor libera. "Gere o resultado do Simulado 02" é:
listar_analises_pendentes com o simulado, escrever a análise de cada aluno,
gravar_analises em lotes até não restar ninguém e, com o ok do professor,
liberar_resultado_simulado. A análise do simulado é escrita para o aluno (em
"você"), só com os números e os comentários que vêm no resumo, sem explicar a
matéria por conta própria.

Toda análise de aluno é sobre o que ele respondeu: os acertos e os erros em que
marcou uma alternativa. Questão em branco entra em uma frase (quantas e em que
prova), nunca como ponto principal nem como padrão.

Análise geral de um aluno: "faz a análise geral do João" é
listar_analises_pendentes só com o aluno, escrever sobre ele para o professor
(em terceira pessoa), mostrar na conversa e, com o ok, gravar_analises sem
simulado. O material é o histórico inteiro: os erros agrupados por tema, o que
ficou em branco contado à parte, as questões repetidas, as provas ao lado da
média de quem fez e o que ele já fez do curso. Fica no acompanhamento do aluno
no portal, de onde o professor imprime para a conversa; o aluno não vê.

Criar, editar, remover e classificar (criar_turma, criar_modulo, criar_submodulo,
editar_modulo, editar_item, remover_do_curso, cadastrar_assunto,
classificar_videos, classificar_questoes, editar_questao, remover_questao,
editar_simulado, remover_simulado, liberar_resultado_simulado) alteram NA HORA, sem rascunho. Antes de chamar qualquer uma
delas, mostre no chat um preview de como vai ficar — o antes e o depois, e
quantos itens publicados ou alunos são afetados — e só chame depois do ok do
professor, dado no próprio chat.

Aula ao vivo: agendar_aula com publicar=true cria a sala no Zoom e a turma já
vê a aula no capítulo. Mesmo combinado: mostre título, dia e hora (Brasília),
duração, turma e capítulo, e só chame com publicar=true depois do ok no chat.

Módulos: moram numa biblioteca e as turmas os recebem (atribuir_turmas,
copiar_modulos); uma aula pode ser só de algumas turmas. Também alteram na
hora: preview e ok no chat antes.

Agenda: eventos por turma, que levam o aluno ao conteúdo ligado (aula,
módulo, aula ao vivo ou simulado) e o liberam na hora do evento. Na foto do
calendário, pergunte sempre as turmas e o dia e a hora de cada uma.
criar_eventos, editar_evento e remover_evento também alteram na hora.

Cronograma: as aulas do ano não se criam uma a uma. Cada turma tem um horário
fixo (definir_horario_da_turma) e a lista de assuntos por semana é uma só para
todas (definir_cronograma); a agenda e a liberação de cada turma saem daí. A
turma presencial recebe só as questões; a online, videoaula e questões. Use
criar_eventos para o que não é aula do cronograma (recesso, aviso). Comece por
ver_cronograma; as que gravam simulam primeiro, sem `gravar`.

Ofensiva semanal: a sequência de semanas que o aluno cumpre. O evento da
agenda ligado a um módulo marca o período dele (início e fim do evento; K03 em
duas semanas = duas semanas de prazo, e quem termina antes ganha as duas). Na
semana conta só o que está nos sub-módulos marcados (criar_modulo com
`ofensiva`, criar_submodulo, definir_ofensiva) — nada conta sem marcar, então
pergunte ao professor o que entra. Ao montar o capítulo de uma semana, use
evento ligado ao módulo, com fim quando ele dura mais de uma semana.

Menu do aluno: cada turma tem o seu, e cada botão é uma feature (curso, aulas
ao vivo, simulados, materiais) recortada por uma categoria livre. definir_menu
e copiar_menu também alteram na hora: preview no chat e ok antes.

Venda do curso: montar_venda cria ou edita, pelo link, o que se vende (preço
do curso no Pix e no cartão, que pode mudar com a data, matrícula, turmas e
último dia de venda); ver_vendas mostra planos, pedidos e quem falta receber o
material. Mostre a tabela no chat e espere o ok antes de montar_venda. Plano
novo nasce fora do ar: o professor confere na tela de Vendas e só então se pede
para pôr no ar.

Ao falar de turmas, capítulos, simulados e alunos, use os nomes que o professor
usa ("Extensivo 2027", "Estequiometria", "João") — as tools resolvem para os
ids sozinhas. Se algo estiver ambíguo, a tool devolve as opções: repasse a
pergunta ao professor em vez de escolher por ele.
""".strip()

mcp = FastMCP(
    name="plataforma-educacional",
    version=os.getenv("MCP_SERVER_VERSION", "0.1.0"),
    instructions=INSTRUCOES,
    auth=construir_auth(),
    middleware=[RegistroDeChamadas(), CatalogoDesatualizado()],
)
