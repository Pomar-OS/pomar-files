#!/usr/bin/python3
"""Testes automatizados do Arquivos (o nosso Finder).

Roda o programa de verdade, invisível (QT_QPA_PLATFORM=offscreen), com teclas reais
(Cmd = Ctrl, como o keyd entrega) e confere o resultado no disco. A Lixeira é isolada
(XDG_DATA_HOME de teste): a Lixeira do usuário nunca é tocada.

Uso (na sessão do usuário, no MacBook): python3 teste_arquivos.py /usr/local/bin/arquivos
(o 85-testes roda este arquivo; filtrar casos: SO="Lixeira" python3 teste_arquivos.py)
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import time
import traceback

BASE = os.path.expanduser('~/.cache/teste-arquivos')
shutil.rmtree(BASE, ignore_errors=True)
os.makedirs(BASE + '/dados')
os.environ['XDG_DATA_HOME'] = BASE + '/dados'   # Lixeira isolada (o KIO segue XDG_DATA_HOME)
os.environ['XDG_CONFIG_HOME'] = BASE + '/config'  # preferências isoladas (modo, barra lateral, ordem)
os.makedirs(BASE + '/config')
for _n in ('user-dirs.dirs', 'user-dirs.locale'):   # as pastas especiais (Documentos…) continuam as reais
    if os.path.exists(os.path.expanduser('~/.config/' + _n)):
        shutil.copy(os.path.expanduser('~/.config/' + _n), BASE + '/config/')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
AREA = BASE + '/area'
GVFS = BASE + '/gvfs'                            # montagens de rede falsas (o GVFS real não é tocado)
os.environ['MACBOOK_SERVIDORES_GVFS'] = GVFS
os.environ['MACBOOK_SERVIDORES_LINKS'] = BASE + '/Servidores'
_mm = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comum', 'macmenu.py')
if 'MACBOOK_MACMENU' not in os.environ and os.path.isfile(_mm):
    os.environ['MACBOOK_MACMENU'] = _mm
_vizinho = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'servidores', 'servidores.py')
if 'MACBOOK_SERVIDORES' not in os.environ and os.path.isfile(_vizinho):
    os.environ['MACBOOK_SERVIDORES'] = _vizinho
LIXO_ARQS = BASE + '/dados/Trash/files'

caminho = sys.argv[1] if len(sys.argv) > 1 else '/usr/local/bin/arquivos'
carregador = importlib.machinery.SourceFileLoader('arquivos', caminho)
spec = importlib.util.spec_from_loader('arquivos', carregador)
arq = importlib.util.module_from_spec(spec)
carregador.exec_module(arq)

from PyQt5.QtCore import Qt, QUrl, QMimeData  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication, QLineEdit, QAbstractItemView, QMessageBox  # noqa: E402

app = QApplication(sys.argv)
app.provedor = arq.Icones()
if arq.SERV:   # a Rede vem de uma lista fixa: nada de procurar servidores de verdade no teste
    arq.SERV.Descoberta.procurar = lambda self: [{'nome': 'NAS da Sala', 'host': 'nas.local', 'urls': ['smb://nas.local']}]

# ---- o que não deve abrir de verdade (programas externos) fica registrado
chamadas = []
_executar = arq.executar


def falso_executar(*args):
    if args[0] == 'kioclient5' and args[1] in ('copy', 'move'):
        return _executar(*args)          # cópias e movimentos são reais
    chamadas.append(args)
    return True


arq.executar = falso_executar
arq.macmenu.executar = falso_executar
avisos = []
arq.QMessageBox.warning = staticmethod(lambda *a, **k: avisos.append(a[2] if len(a) > 2 else '') or QMessageBox.Ok)
arq.Janela.confirmar = lambda self, texto: True

resultados = []


def esperar(ms=300):
    QTest.qWait(ms)


def ate(cond, s=8):
    fim = time.time() + s
    while time.time() < fim:
        if cond():
            return True
        esperar(100)
    return cond()


def preparar():
    shutil.rmtree(AREA, ignore_errors=True)
    os.makedirs(AREA + '/Projetos/2025')
    os.makedirs(AREA + '/Fotos')
    with open(AREA + '/relatório.txt', 'w') as f:
        f.write('olá mundo\n')
    with open(AREA + '/Projetos/plano.md', 'w') as f:
        f.write('# plano\n')
    with open(AREA + '/notas.txt', 'w') as f:
        f.write('notas\n')
    with open(AREA + '/.oculto', 'w') as f:
        f.write('x')
    shutil.rmtree(BASE + '/dados/Trash', ignore_errors=True)
    avisos.clear()
    chamadas.clear()


def janela(modo, pasta=None):
    j = arq.Janela(pasta or AREA)
    j.modo(modo)
    j.show()
    QTest.qWaitForWindowActive(j)
    ate(lambda: j.modelo.rowCount(j.modelo.index(pasta or AREA)) > 0, 5)
    esperar(300)
    return j


def tecla(k, mod=Qt.NoModifier, alvo=None):
    QTest.keyClick(alvo or QApplication.focusWidget(), k, mod)
    esperar(150)


def digitar(texto):
    QTest.keyClicks(QApplication.focusWidget(), texto)
    esperar(100)


def editor():
    f = QApplication.focusWidget()
    return f if isinstance(f, QLineEdit) else None


def caso(nome):
    def deco(fn):
        def rodar():
            preparar()
            try:
                fn()
                resultados.append(('OK', nome, ''))
            except AssertionError as e:
                resultados.append(('FALHA', nome, str(e)))
            except Exception:
                resultados.append(('FALHA', nome, traceback.format_exc().strip().splitlines()[-1]))
            for w in list(arq.Janela.abertas):
                w.close()
            esperar(200)
        rodar.nome = nome
        TESTES.append(rodar)
        return fn
    return deco


TESTES = []
MODOS = {0: 'ícones', 1: 'lista', 2: 'colunas'}


def existe(*partes):
    return os.path.lexists(os.path.join(AREA, *partes))


# ------------------------------------------------------------------ casos

for _m, _nome in MODOS.items():
    def _nova_pasta(m=_m):
        j = janela(m)
        tecla(Qt.Key_N, Qt.ControlModifier | Qt.ShiftModifier)
        assert ate(lambda: existe('pasta sem título')), 'pasta não foi criada'
        assert ate(lambda: editor() is not None, 4), 'o nome não ficou editável'
        assert editor().selectedText() == 'pasta sem título', f'nome não veio selecionado: {editor().selectedText()!r}'
        digitar('Contratos')
        tecla(Qt.Key_Return)
        assert ate(lambda: existe('Contratos')), f'nome digitado não foi aplicado: {sorted(os.listdir(AREA))}'
        assert not existe('pasta sem título'), 'ficou "pasta sem título"'
        assert j.selecao() == [os.path.join(AREA, 'Contratos')], f'pasta renomeada não ficou selecionada: {j.selecao()}'
    caso(f'Nova pasta (Cmd+Shift+N), digitar o nome e Enter — {_nome}')(_nova_pasta)


@caso('Nova pasta nas colunas vai para a coluna ativa, não para dentro da pasta selecionada')
def _():
    j = janela(2)
    j.marcar(AREA + '/Projetos')
    esperar(400)
    tecla(Qt.Key_N, Qt.ControlModifier | Qt.ShiftModifier)
    assert ate(lambda: existe('pasta sem título')), f'criada no lugar errado: {os.listdir(AREA + "/Projetos")}'
    tecla(Qt.Key_Escape)


@caso('Nova pasta nas colunas já abre o nome para editar (digitar e Enter renomeia)')
def _():
    j = janela(2)
    esperar(400)
    tecla(Qt.Key_N, Qt.ControlModifier | Qt.ShiftModifier)
    assert ate(lambda: existe('pasta sem título')), 'não criou'
    assert ate(lambda: isinstance(QApplication.focusWidget(), QLineEdit) and QApplication.focusWidget() is not j.campo), \
        f'editor do nome não abriu (foco: {type(QApplication.focusWidget()).__name__})'
    esperar(300)
    ed = QApplication.focusWidget()
    assert isinstance(ed, QLineEdit) and ed.isVisible(), 'o editor fechou logo depois de abrir'
    QTest.keyClicks(ed, 'Recibos')
    QTest.keyClick(ed, Qt.Key_Return)
    assert ate(lambda: existe('Recibos')), f'não renomeou: {sorted(os.listdir(AREA))}'


@caso('Ícones: toda célula tem a altura da grade (nomes não ficam cortados)')
def _():
    for n in ('a.txt', 'Lista de compras.txt'):
        open(os.path.join(AREA, n), 'w').close()
    j = janela(0)
    v = j.icones
    assert ate(lambda: v.model().rowCount(v.rootIndex()) >= 2), 'não listou'
    g = v.gridSize()
    for r in range(v.model().rowCount(v.rootIndex())):
        i = v.model().index(r, 0, v.rootIndex())
        assert v.visualRect(i).height() >= g.height() - 8, f'{i.data()}: célula de {v.visualRect(i).height()} px'


@caso('Segunda pasta nova vira "pasta sem título 2"')
def _():
    os.mkdir(AREA + '/pasta sem título')
    j = janela(1)
    j.nova_pasta()
    assert ate(lambda: existe('pasta sem título 2'))
    tecla(Qt.Key_Escape)


for _m, _nome in MODOS.items():
    def _renomear(m=_m):
        j = janela(m)
        j.marcar(AREA + '/relatório.txt')
        esperar(300)
        tecla(Qt.Key_Return)
        assert ate(lambda: editor() is not None, 3), 'Enter não abriu a edição do nome'
        assert editor().selectedText() == 'relatório', f'deveria selecionar só o nome, sem extensão: {editor().selectedText()!r}'
        digitar('final')
        tecla(Qt.Key_Return)
        assert ate(lambda: existe('final.txt')), f'não renomeou: {sorted(os.listdir(AREA))}'
    caso(f'Renomear com Enter mantém a extensão — {_nome}')(_renomear)


@caso('Renomear: Esc cancela')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_Return)
    assert ate(lambda: editor() is not None, 3)
    digitar('outro')
    tecla(Qt.Key_Escape)
    esperar(300)
    assert existe('notas.txt') and not existe('outro.txt')


@caso('Renomear para nome em uso avisa e não sobrescreve')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_Return)
    assert ate(lambda: editor() is not None, 3)
    editor().setText('relatório.txt')
    tecla(Qt.Key_Return)
    esperar(400)
    assert existe('notas.txt'), 'o arquivo sumiu'
    assert open(AREA + '/relatório.txt').read() == 'olá mundo\n', 'sobrescreveu o outro arquivo'
    assert any('já está em uso' in a for a in avisos), f'sem aviso: {avisos}'


for _m, _nome in MODOS.items():
    def _lixeira(m=_m):
        j = janela(m)
        j.marcar(AREA + '/Projetos')
        esperar(400)
        tecla(Qt.Key_Backspace, Qt.ControlModifier)
        assert ate(lambda: not existe('Projetos')), 'não foi para a Lixeira'
        assert os.path.isdir(LIXO_ARQS + '/Projetos'), 'não está na Lixeira'
        esperar(800)
        assert j.raiz == AREA, f'saiu da pasta: {j.raiz}'
        for col in j.colunas.findChildren(QAbstractItemView):
            if col is not j.colunas and col.isVisible() and j.visao() is j.colunas:
                c = j.modelo.filePath(col.rootIndex())
                assert c.startswith(AREA), f'uma coluna passou a mostrar {c or "/"}'
        assert j.windowTitle() == 'area', f'título: {j.windowTitle()}'
    caso(f'Mover para a Lixeira (Cmd+Backspace) sem pular para o "/" — {_nome}')(_lixeira)


@caso('Apagar a pasta cuja coluna está aberta e com foco não mostra o "/"')
def _():
    os.mkdir(AREA + '/vazia')
    j = janela(2)
    j.marcar(AREA + '/vazia')
    esperar(500)
    cols = [c for c in j.colunas.findChildren(QAbstractItemView) if c is not j.colunas and c.isVisible()]
    alvo = [c for c in cols if j.modelo.filePath(c.rootIndex()) == AREA + '/vazia']
    if alvo:
        alvo[0].setFocus()
        esperar(100)
    arq.kio('move', AREA + '/vazia', 'trash:/')
    assert ate(lambda: not existe('vazia'))
    esperar(800)
    for col in j.colunas.findChildren(QAbstractItemView):
        if col is not j.colunas and col.isVisible():
            c = j.modelo.filePath(col.rootIndex())
            assert c.startswith(AREA), f'coluna mostrando {c or "/"}'


@caso('A pasta aberta apagada por fora: a janela volta para a pasta de cima')
def _():
    j = janela(1, AREA + '/Projetos/2025')
    shutil.rmtree(AREA + '/Projetos')
    assert ate(lambda: j.raiz == AREA, 5), f'ficou em {j.raiz}'


@caso('Desfazer (Cmd+Z) a ida para a Lixeira põe o item de volta')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_Backspace, Qt.ControlModifier)
    assert ate(lambda: not existe('notas.txt'))
    tecla(Qt.Key_Z, Qt.ControlModifier)
    assert ate(lambda: existe('notas.txt')), 'não voltou'
    assert not os.listdir(LIXO_ARQS), 'ficou cópia na Lixeira'


for _m, _nome in MODOS.items():
    def _foco_ao_abrir(m=_m):
        os.makedirs(AREA + '/Só um')
        with open(AREA + '/Só um/carta.txt', 'w') as f:
            f.write('x')
        j = janela(m, AREA + '/Só um')
        esperar(300)
        f = QApplication.focusWidget()
        assert isinstance(f, QAbstractItemView) and f is not j.colunas, \
            f'ao abrir, o teclado não está na lista (foco: {type(f).__name__})'
        tecla(Qt.Key_A, Qt.ControlModifier)
        tecla(Qt.Key_Return)
        assert ate(lambda: editor() is not None and editor() is not j.campo, 3), 'Cmd+A e Enter não abriram o nome'
        esperar(700)   # nas colunas, a prévia nasce e a rolagem anima: o editor não pode fechar sozinho
        assert editor() is not None and editor() is not j.campo, 'o editor do nome fechou antes de digitar'
        digitar('bilhete')
        tecla(Qt.Key_Return)
        assert ate(lambda: os.path.exists(AREA + '/Só um/bilhete.txt')), sorted(os.listdir(AREA + '/Só um'))
        j.ir(AREA + '/Projetos')
        esperar(300)
        f = QApplication.focusWidget()
        assert isinstance(f, QAbstractItemView) and f is not j.colunas, f'ao trocar de pasta, foco: {type(f).__name__}'
    caso(f'Logo ao abrir, a lista tem o teclado: Cmd+A e Enter renomeiam — {_nome}')(_foco_ao_abrir)


@caso('Colunas: depois de Cmd+Backspace o teclado fica na lista e Cmd+Z põe de volta pelo KIO')
def _():
    j = janela(2)
    j.marcar(AREA + '/notas.txt')
    esperar(400)
    tecla(Qt.Key_Backspace, Qt.ControlModifier)
    assert ate(lambda: not existe('notas.txt'))
    esperar(500)
    assert QApplication.focusWidget() is not j.campo, 'o foco caiu no campo Buscar (ele engoliria o Cmd+Z)'
    tecla(Qt.Key_Z, Qt.ControlModifier)
    assert ate(lambda: existe('notas.txt')), 'não voltou'
    assert not os.listdir(LIXO_ARQS), 'ficou cópia na Lixeira'
    assert not os.listdir(BASE + '/dados/Trash/info'), 'ficou o .trashinfo'


@caso('Cmd+Z logo depois de Cmd+Backspace (o KIO ainda movendo) também põe de volta')
def _():
    j = janela(1)
    j.selecionar([AREA + '/notas.txt', AREA + '/relatório.txt'])
    esperar(200)
    tecla(Qt.Key_Backspace, Qt.ControlModifier)
    tecla(Qt.Key_Z, Qt.ControlModifier)
    assert ate(lambda: existe('notas.txt') and existe('relatório.txt') and not os.listdir(LIXO_ARQS), 10), \
        f'pasta: {sorted(os.listdir(AREA))}, lixeira: {os.listdir(LIXO_ARQS) if os.path.isdir(LIXO_ARQS) else "-"}'


@caso('Renomear nas colunas: Esc cancela e o nome não reabre sozinho')
def _():
    j = janela(2)
    j.marcar(AREA + '/notas.txt')
    esperar(400)
    tecla(Qt.Key_Return)
    assert ate(lambda: editor() is not None, 3)
    tecla(Qt.Key_Escape)
    esperar(1300)
    assert editor() is None or editor() is j.campo, 'o editor reabriu depois do Esc'
    assert existe('notas.txt')


@caso('Desfazer renomear e desfazer nova pasta')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_Return)
    assert ate(lambda: editor() is not None, 3)
    digitar('lembretes')
    tecla(Qt.Key_Return)
    assert ate(lambda: existe('lembretes.txt'))
    tecla(Qt.Key_Z, Qt.ControlModifier)
    assert ate(lambda: existe('notas.txt')), 'renomear não foi desfeito'
    j.nova_pasta()
    assert ate(lambda: existe('pasta sem título'))
    tecla(Qt.Key_Escape)
    j.visao().setFocus()
    tecla(Qt.Key_Z, Qt.ControlModifier)
    assert ate(lambda: not existe('pasta sem título')), 'nova pasta não foi desfeita'


@caso('Duplicar (Cmd+D) cria "nome cópia.ext" e seleciona')
def _():
    j = janela(1)
    j.marcar(AREA + '/relatório.txt')
    esperar(200)
    tecla(Qt.Key_D, Qt.ControlModifier)
    assert ate(lambda: existe('relatório cópia.txt')), sorted(os.listdir(AREA))
    assert ate(lambda: j.selecao() == [AREA + '/relatório cópia.txt'], 3), f'seleção: {j.selecao()}'
    tecla(Qt.Key_D, Qt.ControlModifier)
    assert ate(lambda: existe('relatório cópia 2.txt')), sorted(os.listdir(AREA))


@caso('Copiar (Cmd+C) e colar (Cmd+V) em outra pasta')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_C, Qt.ControlModifier)
    j.ir(AREA + '/Fotos')
    esperar(300)
    tecla(Qt.Key_V, Qt.ControlModifier)
    assert ate(lambda: existe('Fotos', 'notas.txt')), 'não colou'
    assert existe('notas.txt'), 'original sumiu'


@caso('Colar na mesma pasta cria "cópia"')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_C, Qt.ControlModifier)
    tecla(Qt.Key_V, Qt.ControlModifier)
    assert ate(lambda: existe('notas cópia.txt')), sorted(os.listdir(AREA))


@caso('Mover com Cmd+C e Cmd+Opt+V, e desfazer')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_C, Qt.ControlModifier)
    j.ir(AREA + '/Fotos')
    esperar(300)
    tecla(Qt.Key_V, Qt.ControlModifier | Qt.AltModifier)
    assert ate(lambda: existe('Fotos', 'notas.txt') and not existe('notas.txt')), 'não moveu'
    tecla(Qt.Key_Z, Qt.ControlModifier)
    assert ate(lambda: existe('notas.txt') and not existe('Fotos', 'notas.txt')), 'não desfez o movimento'


@caso('Recortar (Cmd+X) e colar move')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_X, Qt.ControlModifier)
    j.ir(AREA + '/Fotos')
    esperar(300)
    tecla(Qt.Key_V, Qt.ControlModifier)
    assert ate(lambda: existe('Fotos', 'notas.txt') and not existe('notas.txt')), 'não moveu'


@caso('Arrastar e soltar: move, e com Ctrl copia')
def _():
    j = janela(1)
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(AREA + '/notas.txt')])
    j.modelo.dropMimeData(m, Qt.MoveAction, -1, -1, j.modelo.index(AREA + '/Fotos'))
    assert ate(lambda: existe('Fotos', 'notas.txt') and not existe('notas.txt')), 'arrastar não moveu'
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(AREA + '/relatório.txt')])
    j.modelo.dropMimeData(m, Qt.CopyAction, -1, -1, j.modelo.index(AREA + '/Fotos'))
    assert ate(lambda: existe('Fotos', 'relatório.txt') and existe('relatório.txt')), 'arrastar com Ctrl não copiou'


@caso('Lixeira dentro do app: lista, Pôr de Volta e Esvaziar')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    j.lixeira()
    assert ate(lambda: not existe('notas.txt'))
    j.marcar(AREA + '/Fotos')
    esperar(200)
    j.lixeira()
    assert ate(lambda: not existe('Fotos'))
    j.ir('trash:/')
    assert j.visao() is j.lixo and j.windowTitle() == 'Lixeira'
    assert ate(lambda: j.lixo.lista.count() == 2, 3), f'itens na Lixeira: {j.lixo.lista.count()}'
    assert not any(c[0] == 'dolphin' for c in chamadas), 'abriu o Dolphin'
    j.lixo.lista.item([j.lixo.lista.item(n).data(Qt.UserRole)[2] for n in range(2)].index(AREA + '/notas.txt')).setSelected(True)
    j.lixo.por_de_volta()
    assert existe('notas.txt'), 'Pôr de Volta falhou'
    j.lixo.esvaziar()
    assert j.lixo.lista.count() == 0 and not os.listdir(LIXO_ARQS), 'Esvaziar falhou'
    assert not existe('Fotos')


@caso('Lixeira da barra lateral abre dentro do app')
def _():
    j = janela(1)
    it = [j.lateral.item(n) for n in range(j.lateral.count()) if j.lateral.item(n).data(Qt.UserRole) == 'trash:/'][0]
    j._foi_lateral(it)
    assert j.visao() is j.lixo, 'não abriu a Lixeira no app'
    assert not chamadas, f'chamou programa externo: {chamadas}'


@caso('Abrir "trash:///" pela linha de comando (Lixeira da dock) abre a Lixeira')
def _():
    j = arq.Janela('trash:/')
    j.show()
    esperar(300)
    assert j.visao() is j.lixo and j.windowTitle() == 'Lixeira'


@caso('Navegação: abrir pasta (Cmd+↓), subir (Cmd+↑), voltar (Cmd+[) e avançar (Cmd+])')
def _():
    j = janela(1)
    j.marcar(AREA + '/Projetos')
    esperar(200)
    tecla(Qt.Key_Down, Qt.ControlModifier)
    assert j.raiz == AREA + '/Projetos', f'Cmd+↓: {j.raiz}'
    tecla(Qt.Key_Up, Qt.ControlModifier)
    assert j.raiz == AREA, f'Cmd+↑: {j.raiz}'
    assert j.selecao() == [AREA + '/Projetos'], 'ao subir, a pasta de onde veio deve ficar selecionada'
    tecla(Qt.Key_BracketLeft, Qt.ControlModifier)
    assert j.raiz == AREA + '/Projetos', f'Cmd+[: {j.raiz}'
    tecla(Qt.Key_BracketRight, Qt.ControlModifier)
    assert j.raiz == AREA, f'Cmd+]: {j.raiz}'


@caso('Atalhos de pastas: Cmd+Shift+H (Início), D (Mesa), O (Documentos), Cmd+Opt+L (Downloads)')
def _():
    j = janela(1)
    for k, mod, alvo in ((Qt.Key_H, Qt.ControlModifier | Qt.ShiftModifier, arq.CASA),
                         (Qt.Key_D, Qt.ControlModifier | Qt.ShiftModifier, arq.pasta(arq.QStandardPaths.DesktopLocation)),
                         (Qt.Key_O, Qt.ControlModifier | Qt.ShiftModifier, arq.pasta(arq.QStandardPaths.DocumentsLocation)),
                         (Qt.Key_L, Qt.ControlModifier | Qt.AltModifier, arq.pasta(arq.QStandardPaths.DownloadLocation))):
        j.ir(AREA)
        tecla(k, mod)
        assert j.raiz == alvo, f'{QTest.__name__} atalho levou a {j.raiz}, esperado {alvo}'


@caso('Ir para a Pasta (Cmd+Shift+G) aceita ~ e caminho de arquivo')
def _():
    j = janela(1)
    j.ir_para('~')
    assert j.raiz == arq.CASA
    j.ir_para(AREA + '/Projetos/plano.md')
    assert j.raiz == AREA + '/Projetos' and j.selecao() == [AREA + '/Projetos/plano.md']
    j.ir_para('/nao/existe')
    assert avisos, 'sem aviso para pasta inexistente'


@caso('Visualizações Cmd+1/2/3 trocam e ficam lembradas')
def _():
    j = janela(2)
    for n, k in enumerate((Qt.Key_1, Qt.Key_2, Qt.Key_3)):
        tecla(k, Qt.ControlModifier)
        assert j.pilha.currentIndex() == n, f'Cmd+{n + 1}'
    assert int(j.cfg.value('modo')) == 2


@caso('Mostrar ocultos (Cmd+Shift+.)')
def _():
    j = janela(1)
    nomes = lambda: [j.modelo.fileName(j.modelo.index(r, 0, j.modelo.index(AREA))) for r in range(j.modelo.rowCount(j.modelo.index(AREA)))]
    assert '.oculto' not in nomes()
    j.a_ocultos.trigger()
    assert ate(lambda: '.oculto' in nomes(), 3), 'oculto não apareceu'
    j.a_ocultos.trigger()
    assert ate(lambda: '.oculto' not in nomes(), 3)


@caso('Buscar (Cmd+F) acha em subpastas e Esc limpa')
def _():
    j = janela(1)
    tecla(Qt.Key_F, Qt.ControlModifier)
    assert QApplication.focusWidget() is j.campo
    digitar('plano')
    assert ate(lambda: j.achados.count() == 1, 5), f'achados: {j.achados.count()}'
    assert j.achados.item(0).data(Qt.UserRole) == AREA + '/Projetos/plano.md'
    j.campo.clear()
    esperar(500)
    assert j.visao() is not j.achados


@caso('Digitar o começo do nome seleciona o item')
def _():
    j = janela(1)
    j.visao().setFocus()
    digitar('no')
    assert j.selecao() == [AREA + '/notas.txt'], f'seleção: {j.selecao()}'


@caso('Visualização Rápida: Espaço abre e fecha, mostra o texto')
def _():
    j = janela(1)
    j.marcar(AREA + '/relatório.txt')
    esperar(200)
    tecla(Qt.Key_Space, alvo=j.visao())
    assert ate(lambda: j.olhada.isVisible(), 2), 'não abriu'
    assert 'olá mundo' in j.olhada.conteudo.texto.toPlainText()
    tecla(Qt.Key_Space, alvo=j.olhada)
    assert ate(lambda: not j.olhada.isVisible(), 2), 'não fechou'


@caso('Abrir arquivo (Cmd+O), Obter Informações (Cmd+I) e Terminal aqui chamam o KDE')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_O, Qt.ControlModifier)
    tecla(Qt.Key_I, Qt.ControlModifier)
    j.a_terminal.trigger()
    term = arq.terminal_padrao()
    ops = [c[1] for c in chamadas if c[0] == 'kioclient5'] + [c[0] for c in chamadas if c[0] == term]
    assert ops == ['exec', 'openProperties', term], chamadas


@caso('Comprimir cria "nome.zip"')
def _():
    j = janela(1)
    j.marcar(AREA + '/Projetos')
    esperar(200)
    j.comprimir()
    assert ate(lambda: existe('Projetos.zip'), 10), 'zip não criado'


@caso('Rodapé no estilo Finder: "N itens, X disponíveis" e "1 de N selecionado"')
def _():
    j = janela(1)
    assert ate(lambda: j.rodape.text().startswith('4 itens, ') and 'disponíveis' in j.rodape.text(), 3), j.rodape.text()
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    assert j.rodape.text().startswith('1 de 4 selecionado,'), j.rodape.text()


@caso('Copiar como caminho (Cmd+Opt+C)')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    esperar(200)
    tecla(Qt.Key_C, Qt.ControlModifier | Qt.AltModifier)
    assert QApplication.clipboard().text() == AREA + '/notas.txt'


@caso('Nova janela (Cmd+N) e fechar (Cmd+W)')
def _():
    j = janela(1)
    antes = len(arq.Janela.abertas)
    tecla(Qt.Key_N, Qt.ControlModifier)
    assert len(arq.Janela.abertas) == antes + 1
    nova = arq.Janela.abertas[-1]
    QTest.qWaitForWindowActive(nova)
    tecla(Qt.Key_W, Qt.ControlModifier, alvo=nova)
    assert ate(lambda: len(arq.Janela.abertas) == antes, 2)


@caso('"Mostrar na pasta" de outros programas (D-Bus ShowItems) abre com o item selecionado')
def _():
    s = arq.Servico(arq.QObject())
    s.ShowItems([QUrl.fromLocalFile(AREA + '/Projetos/plano.md').toString()], '')
    esperar(800)
    j = arq.Janela.abertas[-1]
    assert j.raiz == AREA + '/Projetos' and j.selecao() == [AREA + '/Projetos/plano.md'], (j.raiz, j.selecao())


@caso('Servidor de rede montado aparece em Locais com ⏏; clicar no ⏏ ejeta e sai da pasta')
def _():
    if not arq.SERV:
        raise AssertionError('macbook-servidores não encontrado (defina MACBOOK_SERVIDORES)')
    raiz = GVFS + '/smb-share:server=nas,share=Dados'
    os.makedirs(raiz + '/Relatórios')
    try:
        j = janela(1)
        assert ate(lambda: any(j.lateral.item(n).text() == 'Dados em nas' for n in range(j.lateral.count())), 3), \
            'o compartilhamento não apareceu na barra lateral'
        it = next(j.lateral.item(n) for n in range(j.lateral.count()) if j.lateral.item(n).text() == 'Dados em nas')
        assert it.data(arq.DelegadoLateral.EJETAVEL), 'sem botão de ejetar'
        j._foi_lateral(it)
        assert j.raiz == raiz, j.raiz
        r = arq.DelegadoLateral.area_ejetar(j.lateral.visualItemRect(it))
        from PyQt5.QtGui import QMouseEvent
        from PyQt5.QtCore import QEvent
        ev = QMouseEvent(QEvent.MouseButtonPress, r.center(), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        app.sendEvent(j.lateral.viewport(), ev)
        assert ('gio', 'mount', '-u', raiz) in chamadas, chamadas
        assert j.raiz == arq.CASA, f'continuou na pasta ejetada: {j.raiz}'
    finally:
        shutil.rmtree(GVFS, ignore_errors=True)


@caso('Rede na barra lateral e Ir ▸ Conectar ao Servidor (Cmd+K)')
def _():
    if not arq.SERV:
        raise AssertionError('macbook-servidores não encontrado (defina MACBOOK_SERVIDORES)')
    j = janela(1)
    arq.SERV.Descoberta.instancia().pedir(agora=True)
    textos = lambda: [j.lateral.item(n).text() for n in range(j.lateral.count())]  # noqa: E731
    assert ate(lambda: 'NAS da Sala' in textos(), 4), textos()
    assert 'Rede' in textos() and 'Conectar ao Servidor…' in textos()
    abertos = []
    j.conectar = lambda url=None, dialogo=False: abertos.append(url)
    it = next(j.lateral.item(n) for n in range(j.lateral.count()) if j.lateral.item(n).text() == 'NAS da Sala')
    j._foi_lateral(it)
    assert abertos == ['smb://nas.local'], abertos
    del j.conectar
    tecla(Qt.Key_K, Qt.ControlModifier, alvo=j.visao())
    assert ate(lambda: isinstance(QApplication.activeModalWidget() or getattr(j, 'dialogo_conectar', None),
                                  arq.SERV.DialogoConectar), 2), 'Cmd+K não abriu a janela'
    j.dialogo_conectar.reject()


# ------------------------------------------------------------------ botão direito igual ao do macOS

from PyQt5.QtCore import QPoint  # noqa: E402
from PyQt5.QtGui import QImage, QColor  # noqa: E402
import zipfile  # noqa: E402
import io  # noqa: E402
import contextlib  # noqa: E402

T = arq.macmenu.textos
achar = arq.macmenu.achar
arq.apps_para = lambda c: [('Kate', '/x/kate.desktop', True), ('Vim', '/x/vim.desktop', False)]
ETQ = '[etiquetas]'
PERTO = arq.macmenu.nome_marca('compartilhar.item', 'Aparelhos por Perto')   # AirDrop na marca apple
MAIL = arq.macmenu.nome_marca('mail', 'Correio')
COMP = ['Compartilhar', [PERTO, MAIL]]


def ponto(j, c):
    return j.lista.visualRect(j.modelo.index(c)).center()


def menu_em(j, c):
    return j.montar_menu(ponto(j, c))


def menu_vazio(j):
    return j.montar_menu(QPoint(8, j.lista.viewport().height() - 8))


def item_lateral(j, texto):
    return next(j.lateral.item(n) for n in range(j.lateral.count()) if j.lateral.item(n).text() == texto)


def menu_lateral(j, texto):
    return j.montar_menu_lateral(j.lateral.visualItemRect(item_lateral(j, texto)).center())


def sem_icones(m):
    for a in m.actions():
        assert not a.isIconVisibleInMenu() or a.icon().isNull(), f'ícone em {a.text()!r}'
        if a.menu():
            sem_icones(a.menu())


MENU_ARQUIVO = ['Abrir', ['Abrir com', ['Kate (padrão)', '—', 'Vim', '—', 'Outro…']], '—',
                'Mover para a Lixeira', '—',
                'Obter Informações', 'Renomear', 'Comprimir “relatório.txt”', 'Duplicar', 'Criar Atalho',
                'Visualização Rápida', '—', 'Copiar', COMP, '—', ETQ, 'Etiquetas…', '—',
                ['Ações Rápidas', ['Personalizar…']], ['Serviços', ['Mostrar no Dolphin']]]


@caso('Menu de arquivo: itens e ordem do Finder, sem ícones; o clique seleciona o item')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    m = menu_em(j, AREA + '/relatório.txt')
    assert j.selecao() == [AREA + '/relatório.txt'], f'seleção: {j.selecao()}'
    assert T(m) == MENU_ARQUIVO, T(m)
    sem_icones(m)
    assert not achar(m, 'Ações Rápidas', 'Personalizar…').isEnabled()
    achar(m, 'Abrir com', 'Vim').trigger()
    assert ('gio', 'launch', '/x/vim.desktop', AREA + '/relatório.txt') in chamadas, chamadas


@caso('Menu de arquivo: Abrir, Obter Informações, Renomear, Copiar e Mover para a Lixeira funcionam')
def _():
    j = janela(1)
    c = AREA + '/relatório.txt'
    achar(menu_em(j, c), 'Abrir').trigger()
    achar(menu_em(j, c), 'Obter Informações').trigger()
    assert [x[1] for x in chamadas if x[0] == 'kioclient5'] == ['exec', 'openProperties'], chamadas
    achar(menu_em(j, c), 'Copiar').trigger()
    assert [u.toLocalFile() for u in QApplication.clipboard().mimeData().urls()] == [c]
    achar(menu_em(j, c), 'Renomear').trigger()
    assert ate(lambda: editor() is not None, 3), 'Renomear não abriu a edição'
    tecla(Qt.Key_Escape)
    achar(menu_em(j, c), 'Mover para a Lixeira').trigger()
    assert ate(lambda: not existe('relatório.txt')) and os.path.exists(LIXO_ARQS + '/relatório.txt'), 'não foi para a Lixeira'


@caso('Menu de pasta: Abrir em Nova Aba e Serviços ▸ Terminal na Pasta')
def _():
    j = janela(1)
    c = AREA + '/Projetos'
    m = menu_em(j, c)
    t = T(m)
    assert t[:3] == ['Abrir', 'Abrir em Nova Aba', '—'] and 'Abrir com' not in str(t), t
    assert 'Comprimir “Projetos”' in t, t
    assert t[-1] == ['Serviços', ['Nova Janela do Terminal na Pasta', 'Nova Aba do Terminal na Pasta', '—', 'Abrir no Dolphin']], t[-1]
    achar(m, 'Serviços', 'Nova Janela do Terminal na Pasta').trigger()
    achar(m, 'Serviços', 'Nova Aba do Terminal na Pasta').trigger()
    term = arq.terminal_padrao()
    assert (term, '--workdir', c) in chamadas and (term, '--new-tab', '--workdir', c) in chamadas, chamadas
    antes = len(arq.Janela.abertas)
    achar(m, 'Abrir em Nova Aba').trigger()
    assert len(arq.Janela.abertas) == antes + 1 and arq.Janela.abertas[-1].raiz == c
    achar(menu_em(j, c), 'Abrir').trigger()
    assert j.raiz == c, 'Abrir na pasta não entrou nela'


@caso('Seleção múltipla: itens do Finder, Comprimir N Itens e Nova Pasta com Seleção')
def _():
    j = janela(1)
    j.selecionar([AREA + '/notas.txt', AREA + '/relatório.txt'])
    m = menu_em(j, AREA + '/notas.txt')
    assert T(m) == ['Abrir', '—', 'Mover para a Lixeira', '—', 'Obter Informações', 'Renomear…', 'Comprimir 2 Itens',
                    'Duplicar', 'Criar Atalho', 'Visualização Rápida de 2 Itens', '—', 'Copiar 2 Itens', COMP,
                    '—', 'Nova Pasta com Seleção (2 Itens)', '—', ETQ, 'Etiquetas…'], T(m)
    achar(m, 'Comprimir 2 Itens').trigger()
    assert ate(lambda: existe('Arquivo.zip'), 10), sorted(os.listdir(AREA))
    assert sorted(zipfile.ZipFile(AREA + '/Arquivo.zip').namelist()) == ['notas.txt', 'relatório.txt']
    j.selecionar([AREA + '/notas.txt', AREA + '/relatório.txt'])
    m = menu_em(j, AREA + '/notas.txt')
    achar(m, 'Nova Pasta com Seleção (2 Itens)').trigger()
    assert ate(lambda: existe('Nova Pasta com Itens', 'notas.txt') and existe('Nova Pasta com Itens', 'relatório.txt')), \
        sorted(os.listdir(AREA))
    tecla(Qt.Key_Escape)


@caso('Renomear… vários itens troca um trecho do nome sem sobrescrever')
def _():
    open(AREA + '/notas 2.txt', 'w').close()
    feitos, erros = arq.renomear_lote([AREA + '/notas.txt', AREA + '/notas 2.txt', AREA + '/relatório.txt'], 'notas', 'lembrete')
    assert existe('lembrete.txt') and existe('lembrete 2.txt') and existe('relatório.txt'), sorted(os.listdir(AREA))
    feitos, erros = arq.renomear_lote([AREA + '/lembrete.txt'], 'lembrete', 'relatório')
    assert erros and existe('lembrete.txt'), 'sobrescreveu'


@caso('Área vazia: Nova Pasta, Obter Informações, Colar Item só com arquivos copiados, Ordenar Por')
def _():
    j = janela(1)
    QApplication.clipboard().setText('só texto')
    j.marcar(AREA + '/notas.txt')
    m = menu_vazio(j)
    assert j.selecao() == [], 'o clique no vazio deveria tirar a seleção'
    esperado = ['Nova Pasta', '—', 'Obter Informações', '—', 'Usar Grupos',
                ['Ordenar Por', ['Nome', 'Tipo', 'Data da Última Abertura', 'Data de Adição', 'Data de Modificação',
                                 'Data de Criação', 'Tamanho', 'Etiquetas']],
                'Mostrar Opções de Visualização', '—',
                ['Serviços', ['Nova Janela do Terminal na Pasta', 'Nova Aba do Terminal na Pasta', '—', 'Abrir no Dolphin']]]
    assert T(m) == esperado, T(m)
    assert not achar(m, 'Usar Grupos').isEnabled() and not achar(m, 'Ordenar Por', 'Data de Criação').isEnabled()
    assert achar(m, 'Ordenar Por', 'Nome').isChecked()
    achar(m, 'Ordenar Por', 'Tamanho').trigger()
    assert j.ordem_atual() == 1 and j.lista.header().sortIndicatorOrder() == Qt.DescendingOrder
    arq.copiar_para_area([AREA + '/notas.txt'])
    m = menu_vazio(j)
    assert T(m)[4] == 'Colar Item', T(m)
    j.ir(AREA + '/Fotos')
    esperar(300)
    achar(menu_vazio(j), 'Colar Item').trigger()
    assert ate(lambda: existe('Fotos', 'notas.txt')), 'Colar Item não colou'
    achar(menu_vazio(j), 'Nova Pasta').trigger()
    assert ate(lambda: existe('Fotos', 'pasta sem título')), 'Nova Pasta falhou'
    tecla(Qt.Key_Escape)
    achar(menu_vazio(j), 'Mostrar Opções de Visualização').trigger()
    assert j.dialogo_opcoes.isVisible()
    j.op_tamanho.setValue(96)
    assert j.icones.iconSize().width() == 96
    j.dialogo_opcoes.close()


@caso('Área vazia nas colunas usa a pasta da coluna clicada')
def _():
    j = janela(2)
    j.marcar(AREA + '/Projetos')
    esperar(500)
    cols = [c for c in j.colunas.findChildren(QAbstractItemView) if c is not j.colunas and c.isVisible()
            and c.parent() is j.colunas.viewport() and j.modelo.filePath(c.rootIndex()) == AREA + '/Projetos']
    assert cols, 'coluna de Projetos não apareceu'
    g = cols[0].geometry()
    m = j.montar_menu(QPoint(g.center().x(), g.bottom() - 6))
    achar(m, 'Nova Pasta').trigger()
    assert ate(lambda: existe('Projetos', 'pasta sem título')), sorted(os.listdir(AREA + '/Projetos'))
    tecla(Qt.Key_Escape)


@caso('Duplicar, Criar Atalho e Comprimir pelo menu')
def _():
    j = janela(1)
    c = AREA + '/relatório.txt'
    achar(menu_em(j, c), 'Duplicar').trigger()
    assert ate(lambda: existe('relatório cópia.txt')), sorted(os.listdir(AREA))
    achar(menu_em(j, c), 'Criar Atalho').trigger()
    assert os.path.islink(AREA + '/relatório atalho.txt') and os.readlink(AREA + '/relatório atalho.txt') == c
    achar(menu_em(j, c), 'Comprimir “relatório.txt”').trigger()
    assert ate(lambda: existe('relatório.txt.zip'), 10)
    assert zipfile.ZipFile(AREA + '/relatório.txt.zip').read('relatório.txt') == 'olá mundo\n'.encode()
    achar(menu_em(j, AREA + '/Projetos'), 'Comprimir “Projetos”').trigger()
    assert ate(lambda: existe('Projetos.zip'), 10)
    nomes = zipfile.ZipFile(AREA + '/Projetos.zip').namelist()
    assert 'Projetos/plano.md' in nomes and 'Projetos/2025/' in nomes, nomes
    assert not [n for n in os.listdir(AREA) if n.endswith('.parcial')], 'ficou arquivo temporário'
    tecla(Qt.Key_Z, Qt.ControlModifier, alvo=j.visao())
    assert ate(lambda: not existe('Projetos.zip')), 'Desfazer não tirou o zip'


@caso('Visualização Rápida pelo menu abre a prévia')
def _():
    j = janela(1)
    achar(menu_em(j, AREA + '/relatório.txt'), 'Visualização Rápida').trigger()
    assert ate(lambda: j.olhada.isVisible(), 2) and 'olá mundo' in j.olhada.conteudo.texto.toPlainText()
    j.olhada.close()


@caso('Etiquetas: bolinha liga e desliga (user.xdg.tags), Etiquetas… edita, aparecem marcadas')
def _():
    j = janela(1)
    c = AREA + '/notas.txt'
    m = menu_em(j, c)
    bolas = achar(m, ETQ).defaultWidget()
    bolas.clicar(0)
    assert arq.etiquetas_de(c) == ['Vermelho'], arq.etiquetas_de(c)
    assert os.getxattr(c, 'user.xdg.tags') == b'Vermelho'
    m = menu_em(j, c)
    assert achar(m, ETQ).defaultWidget().marcadas == {'Vermelho'}
    achar(m, ETQ).defaultWidget().clicar(0)
    assert arq.etiquetas_de(c) == [], 'não desligou'
    velho = arq.QInputDialog.getText
    arq.QInputDialog.getText = staticmethod(lambda *a, **k: ('Azul, Trabalho', True))
    try:
        achar(menu_em(j, c), 'Etiquetas…').trigger()
    finally:
        arq.QInputDialog.getText = velho
    assert arq.etiquetas_de(c) == ['Azul', 'Trabalho'], arq.etiquetas_de(c)
    j.selecionar([c, AREA + '/relatório.txt'])
    achar(menu_em(j, c), ETQ).defaultWidget().clicar(4)
    assert 'Azul' in arq.etiquetas_de(AREA + '/relatório.txt') and arq.etiquetas_de(c) == ['Azul', 'Trabalho']
    j.lista.grab()  # desenha as bolinhas sem erro


@caso('Compartilhar ▸ AirDrop/Aparelhos por Perto (arquivos e pastas, Tossbox) e e-mail (só arquivos)')
def _():
    j = janela(1)
    tossbox = bool(shutil.which('macbook-compartilhar'))
    m = menu_em(j, AREA + '/notas.txt')
    a = achar(m, 'Compartilhar', PERTO)
    assert a and a.isEnabled() == tossbox, (T(m, True), tossbox)
    chamadas.clear()
    a.trigger()
    if tossbox:
        assert ('macbook-compartilhar', AREA + '/notas.txt') in chamadas, chamadas
    a = achar(menu_em(j, AREA + '/notas.txt'), 'Compartilhar', MAIL)
    assert a.isEnabled() == bool(shutil.which('xdg-email'))
    a.trigger()
    if shutil.which('xdg-email'):
        assert ('xdg-email', '--attach', AREA + '/notas.txt') in chamadas, chamadas
    m = menu_em(j, AREA + '/Fotos')
    assert not achar(m, 'Compartilhar', MAIL).isEnabled(), 'pasta por e-mail'
    assert achar(m, 'Compartilhar', PERTO).isEnabled() == tossbox, 'pasta pelo Tossbox'


@caso('Ações Rápidas de imagem: Girar para a Esquerda e Criar PDF')
def _():
    img = QImage(40, 20, QImage.Format_RGB32)
    img.fill(QColor('red'))
    img.save(AREA + '/foto.png')
    j = janela(1)
    m = menu_em(j, AREA + '/foto.png')
    assert T(m)[-2] == ['Ações Rápidas', ['Girar para a Esquerda', 'Criar PDF', '—', 'Personalizar…']], T(m)[-2]
    achar(m, 'Ações Rápidas', 'Girar para a Esquerda').trigger()
    g = QImage(AREA + '/foto.png')
    assert (g.width(), g.height()) == (20, 40), (g.width(), g.height())
    achar(menu_em(j, AREA + '/foto.png'), 'Ações Rápidas', 'Criar PDF').trigger()
    assert existe('foto.pdf') and open(AREA + '/foto.pdf', 'rb').read(4) == b'%PDF'
    # Serviços ▸ Definir Imagem como Plano de Fundo (como o "Definir Imagem da Mesa" do Finder)
    m = menu_em(j, AREA + '/foto.png')
    assert T(m)[-1] == ['Serviços', ['Definir Imagem como Plano de Fundo', '—', 'Mostrar no Dolphin']], T(m)[-1]
    achar(m, 'Serviços', 'Definir Imagem como Plano de Fundo').trigger()
    assert ('macbook-fundo', 'aplicar', AREA + '/foto.png') in chamadas, chamadas


@caso('Lixeira: menu do item (Colocar de Volta…) e do vazio (Esvaziar Lixeira)')
def _():
    j = janela(1)
    j.marcar(AREA + '/notas.txt')
    j.lixeira()
    assert ate(lambda: not existe('notas.txt'))
    j.ir('trash:/')
    assert ate(lambda: j.lixo.lista.count() == 1, 3)
    lst = j.lixo.lista
    m = j.lixo.montar_menu(lst.visualItemRect(lst.item(0)).center())
    assert T(m) == ['Colocar de Volta', 'Apagar Imediatamente…', '—', 'Obter Informações', 'Copiar'], T(m)
    achar(m, 'Obter Informações').trigger()
    assert chamadas[-1][:2] == ('kioclient5', 'openProperties'), chamadas
    achar(m, 'Copiar').trigger()
    assert QApplication.clipboard().mimeData().urls()[0].toLocalFile().startswith(LIXO_ARQS)
    m = j.lixo.montar_menu(QPoint(5, lst.viewport().height() - 5))
    assert T(m, True) == ['Esvaziar Lixeira'] and not lst.selectedItems(), T(m, True)
    m = j.lixo.montar_menu(lst.visualItemRect(lst.item(0)).center())
    achar(m, 'Colocar de Volta').trigger()
    assert existe('notas.txt'), 'Colocar de Volta falhou'
    j.lixo.atualizar()
    m = j.lixo.montar_menu(QPoint(5, 5))
    assert T(m, True) == ['Esvaziar Lixeira (x)'], T(m, True)


@caso('Barra lateral, favorito: itens do Finder, Remover da Barra Lateral e Mostrar na Pasta Recipiente')
def _():
    j = janela(1)
    fav = next(t for t, c, _ in arq.ESPECIAIS if t != 'Início' and os.path.isdir(c))
    caminho = dict((t, c) for t, c, _ in arq.ESPECIAIS)[fav]
    m = menu_lateral(j, fav)
    assert T(m, True) == ['Abrir em Nova Aba', '—', 'Mostrar na Pasta Recipiente', 'Obter Informações', '—',
                          'Remover da Barra Lateral', '—',
                          ['Compartilhar', [PERTO + ('' if shutil.which('macbook-compartilhar') else ' (x)'),
                                            MAIL + ' (x)']]], T(m, True)
    achar(m, 'Mostrar na Pasta Recipiente').trigger()
    assert j.raiz == os.path.dirname(caminho), j.raiz
    achar(m, 'Remover da Barra Lateral').trigger()
    assert fav not in [j.lateral.item(n).text() for n in range(j.lateral.count())], 'não saiu da barra lateral'
    j.restaurar_lateral()
    assert fav in [j.lateral.item(n).text() for n in range(j.lateral.count())], 'não voltou'


@caso('Barra lateral: disco/servidor montado (Ejetar “nome”), Computador, Lixeira e Rede')
def _():
    if not arq.SERV:
        raise AssertionError('macbook-servidores não encontrado (defina MACBOOK_SERVIDORES)')
    raiz = GVFS + '/smb-share:server=nas,share=Dados'
    os.makedirs(raiz)
    try:
        j = janela(1)
        assert ate(lambda: any(j.lateral.item(n).text() == 'Dados em nas' for n in range(j.lateral.count())), 3)
        m = menu_lateral(j, 'Dados em nas')
        assert T(m, True) == ['Abrir em Nova Aba', '—', 'Obter Informações', '—', 'Ejetar “Dados em nas”', '—',
                              'Reconectar ao Iniciar a Sessão (x)'], T(m, True)
        achar(m, 'Ejetar “Dados em nas”').trigger()
        assert ('gio', 'mount', '-u', raiz) in chamadas, chamadas
        assert T(menu_lateral(j, 'Computador')) == ['Abrir em Nova Aba', '—', 'Obter Informações']
        assert T(menu_lateral(j, 'Lixeira'), True) == ['Abrir em Nova Aba', '—', 'Esvaziar Lixeira (x)']
        arq.SERV.Descoberta.instancia().pedir(agora=True)
        assert ate(lambda: any(j.lateral.item(n).text() == 'NAS da Sala' for n in range(j.lateral.count())), 4)
        m = menu_lateral(j, 'NAS da Sala')
        assert T(m) == ['Conectar', 'Conectar Como…', '—', 'Copiar Endereço'], T(m)
        achar(m, 'Copiar Endereço').trigger()
        assert QApplication.clipboard().text() == 'smb://nas.local'
        assert T(menu_lateral(j, 'Conectar ao Servidor…')) == ['Conectar ao Servidor…']
    finally:
        shutil.rmtree(GVFS, ignore_errors=True)


@caso('Linha de comando --menu-arquivo (Mesa): mostra o menu e delega Renomear')
def _():
    mostrados = []
    velho = arq.macmenu.Menu.mostrar

    def falso(self, pos):
        mostrados.append((pos, T(self)))
        achar(self, 'Renomear').trigger()
    arq.macmenu.Menu.mostrar = falso
    saida = io.StringIO()
    try:
        with contextlib.redirect_stdout(saida):
            r = arq.menu_cli(30, 40, [AREA + '/relatório.txt'], ['renomear'])
    finally:
        arq.macmenu.Menu.mostrar = velho
        app.setQuitOnLastWindowClosed(True)
    assert r == 0 and mostrados and mostrados[0][0] == QPoint(30, 40), mostrados
    assert mostrados[0][1] == MENU_ARQUIVO, mostrados[0][1]
    assert saida.getvalue() == f'renomear\t{AREA}/relatório.txt\n', repr(saida.getvalue())
    assert arq.menu_cli(1, 1, ['/nao/existe']) == 2

# ------------------------------------------------------------------ pacotes (zip, tar, 7z): como o Finder

import tarfile  # noqa: E402
import subprocess  # noqa: E402
SENHA = 'Sésamo-7319'


def fazer_zip(nome, itens, pasta=None):
    """itens: {nome dentro do zip: conteúdo (str) ou None para pasta}"""
    c = os.path.join(pasta or AREA, nome)
    with zipfile.ZipFile(c, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, t in itens.items():
            z.writestr(n, '' if t is None else t)
    return c


def sem_temporarios(pasta=None):
    resto = [x for x in os.listdir(pasta or AREA) if x.endswith(('.expandindo', '.parcial'))]
    assert not resto, f'sobrou temporário: {resto}'


def expandiu(j, alvo, s=10):
    assert ate(lambda: os.path.exists(alvo) and not arq.TRABALHOS, s), f'não expandiu em {alvo}: {sorted(os.listdir(AREA))} {avisos}'
    assert ate(lambda: j.selecao() == [alvo], 8), f'resultado não ficou selecionado: {j.selecao()}'
    sem_temporarios(os.path.dirname(alvo))


@caso('Comprimir: "nome.zip", "Arquivo.zip" e "Arquivo 2.zip"; o zip novo fica selecionado com o nome em edição')
def _():
    j = janela(1)
    j.marcar(AREA + '/Projetos')
    esperar(200)
    j.comprimir()
    assert ate(lambda: existe('Projetos.zip') and not arq.TRABALHOS, 10), 'zip não criado'
    with zipfile.ZipFile(AREA + '/Projetos.zip') as z:
        assert sorted(z.namelist()) == ['Projetos/2025/', 'Projetos/plano.md'], z.namelist()
        assert z.read('Projetos/plano.md') == b'# plano\n'
    assert ate(lambda: editor() is not None, 4), 'o nome do zip não ficou editável'
    assert editor().selectedText() == 'Projetos', f'selecionou {editor().selectedText()!r}'
    tecla(Qt.Key_Escape)
    for esperado in ('Arquivo.zip', 'Arquivo 2.zip'):
        j.selecionar([AREA + '/notas.txt', AREA + '/relatório.txt'])
        esperar(200)
        j.comprimir()
        assert ate(lambda: existe(esperado) and not arq.TRABALHOS, 10), f'{esperado} não criado: {os.listdir(AREA)}'
        tecla(Qt.Key_Escape)
    with zipfile.ZipFile(AREA + '/Arquivo 2.zip') as z:
        assert sorted(z.namelist()) == ['notas.txt', 'relatório.txt'], z.namelist()
    sem_temporarios()


@caso('Comprimir mostra a barra de progresso no ícone dos Arquivos na Dock e tira no fim (LauncherEntry)')
def _():
    if arq.dock_emblema is None:
        return
    os.environ['POMAR_DOCK_EMBLEMA_MUDO'] = '1'
    arq.dock_emblema._ultimo.clear()
    arq.dock_emblema.enviados.clear()
    t = arq.Tarefa('teste')
    arq.TRABALHOS.append(t)
    t._ultimo = 40
    arq.progresso_na_dock()
    arq.TRABALHOS.remove(t)
    arq.progresso_na_dock()
    env = [p for a, p in arq.dock_emblema.enviados if a == 'arquivos']
    assert env[:1] == [{'progress': 0.4, 'progress-visible': True}] and env[-1] == {'progress-visible': False}, env


@caso('Abrir um .zip (Cmd+O / clique duplo) expande ao lado na pasta "nome", sem abrir o Ark; resultado selecionado')
def _():
    fazer_zip('Fotos de Férias.zip', {'a.txt': 'A', 'sub/b.txt': 'B', '__MACOSX/._a.txt': 'lixo', 'sub/.DS_Store': 'x'})
    j = janela(1)
    j.marcar(AREA + '/Fotos de Férias.zip')
    esperar(200)
    tecla(Qt.Key_O, Qt.ControlModifier)
    alvo = AREA + '/Fotos de Férias'
    expandiu(j, alvo)
    assert sorted(os.listdir(alvo)) == ['a.txt', 'sub'], os.listdir(alvo)
    assert os.listdir(alvo + '/sub') == ['b.txt'] and open(alvo + '/sub/b.txt').read() == 'B'
    assert not [c for c in chamadas if c[0] in ('kioclient5', 'ark', 'gio')], f'chamou programa externo: {chamadas}'
    assert oct(os.stat(alvo).st_mode & 0o777) != oct(0o700), 'pasta ficou com a permissão do temporário'
    # abrir de novo: "Fotos de Férias 2"
    j.marcar(AREA + '/Fotos de Férias.zip')
    esperar(200)
    j.abrir()
    expandiu(j, AREA + '/Fotos de Férias 2')


@caso('Expandir: um único item no topo sai direto; nome em uso vira "nome 2" (pasta) e "nome 2.ext" (arquivo)')
def _():
    fazer_zip('Projetos.zip', {'Projetos/': None, 'Projetos/novo.md': 'n'})
    fazer_zip('notas.zip', {'notas.txt': 'de dentro'})
    j = janela(1)
    j.marcar(AREA + '/Projetos.zip')
    esperar(200)
    j.abrir()
    expandiu(j, AREA + '/Projetos 2')
    assert os.listdir(AREA + '/Projetos 2') == ['novo.md']
    assert os.listdir(AREA + '/Projetos') != ['novo.md'], 'mexeu na pasta que já existia'
    j.marcar(AREA + '/notas.zip')
    esperar(200)
    j.abrir()
    expandiu(j, AREA + '/notas 2.txt')
    assert open(AREA + '/notas 2.txt').read() == 'de dentro' and open(AREA + '/notas.txt').read() == 'notas\n'


@caso('Expandir .tar.gz, .tgz, .tar.xz e .tar.bz2')
def _():
    j = janela(1)
    for ext, modo in (('.tar.gz', 'w:gz'), ('.tgz', 'w:gz'), ('.tar.xz', 'w:xz'), ('.tar.bz2', 'w:bz2')):
        c = AREA + '/pacote' + ext
        with tarfile.open(c, modo) as t:
            t.add(AREA + '/Projetos', 'Projetos')
            t.add(AREA + '/notas.txt', 'notas.txt')
        assert ate(lambda: j.modelo.index(c).isValid(), 4), f'{c} não apareceu'
        j.marcar(c)
        esperar(300)
        j.abrir()
        alvo = arq.nome_sem_conflito(AREA, 'pacote')
        expandiu(j, alvo)
        assert sorted(os.listdir(alvo)) == ['Projetos', 'notas.txt'], (ext, os.listdir(alvo))
        assert open(alvo + '/Projetos/plano.md').read() == '# plano\n', ext


@caso('Expandir não deixa nada sair da pasta (../, caminho absoluto, link para fora)')
def _():
    fazer_zip('mau.zip', {'../../fora.txt': 'x', '/abs.txt': 'y', 'ok.txt': 'z'})
    c = AREA + '/mau.tar.gz'
    with tarfile.open(c, 'w:gz') as t:
        for nome in ('../fora2.txt', 'bom.txt'):
            i = tarfile.TarInfo(nome)
            i.size = 1
            t.addfile(i, io.BytesIO(b'1'))
        i = tarfile.TarInfo('link')
        i.type, i.linkname = tarfile.SYMTYPE, '/etc/passwd'
        t.addfile(i)
    j = janela(1)
    j.marcar(AREA + '/mau.zip')
    esperar(200)
    j.abrir()
    expandiu(j, AREA + '/mau')
    assert sorted(os.listdir(AREA + '/mau')) == ['abs.txt', 'fora.txt', 'ok.txt'], os.listdir(AREA + '/mau')
    j.marcar(c)
    esperar(200)
    j.abrir()
    expandiu(j, AREA + '/bom.txt')
    for fora in (BASE + '/fora.txt', BASE + '/fora2.txt', AREA + '/fora2.txt', os.path.dirname(BASE) + '/fora.txt'):
        assert not os.path.exists(fora), f'escapou: {fora}'


def zip_com_senha(nome):
    c = AREA + '/' + nome
    with open(AREA + '/segredo.txt', 'w') as f:
        f.write('conteúdo secreto\n')
    if shutil.which('zip'):
        subprocess.run(['zip', '-q', '-j', '-P', SENHA, c, AREA + '/segredo.txt'], check=True)
    else:
        subprocess.run(['7z', 'a', '-bso0', '-p' + SENHA, '-mem=ZipCrypto', c, AREA + '/segredo.txt'], check=True)
    os.remove(AREA + '/segredo.txt')
    return c


@caso('Zip com senha: a folha pede a senha, senha errada pede de novo, Cancelar não cria nada; a senha não fica em lugar nenhum')
def _():
    if not (shutil.which('zip') or shutil.which('7z')):
        return
    c = zip_com_senha('Cofre.zip')
    pedidos, respostas = [], ['errada', SENHA]
    velho = arq.pedir_senha
    arq.pedir_senha = lambda pai, p, errada=False: pedidos.append((pai, p, errada)) or (respostas.pop(0) if respostas else None)
    saida = io.StringIO()
    try:
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            j = janela(1)
            j.marcar(c)
            esperar(200)
            j.abrir()
            expandiu(j, AREA + '/segredo.txt')
            assert [(p[0] is j, p[2]) for p in pedidos] == [(True, False), (True, True)], pedidos
            assert open(AREA + '/segredo.txt').read() == 'conteúdo secreto\n'
            # cancelar a folha: nada é criado
            pedidos.clear()
            os.remove(AREA + '/segredo.txt')
            j.marcar(c)
            esperar(200)
            j.abrir()
            assert ate(lambda: pedidos and not arq.TRABALHOS, 8), 'não pediu a senha'
            esperar(300)
            assert not existe('segredo.txt') and not existe('Cofre'), sorted(os.listdir(AREA))
            sem_temporarios()
    finally:
        arq.pedir_senha = velho
    assert SENHA not in saida.getvalue(), 'a senha apareceu na saída'
    for raiz, _, arqs in os.walk(BASE):
        for a in arqs:
            f = os.path.join(raiz, a)
            if f != c and os.path.isfile(f):
                with open(f, 'rb') as x:
                    assert SENHA.encode() not in x.read(), f'a senha ficou gravada em {f}'
    f = arq.FolhaSenha(None, c, True)
    assert f.campo.echoMode() == QLineEdit.Password and 'incorreta' in f.aviso.text(), f.aviso.text()
    assert '“Cofre.zip” está protegido por senha.' in [w.text() for w in f.findChildren(arq.QLabel)]
    f.deleteLater()


@caso('Pacote danificado ou formato sem motor: aviso em português claro, sem temporário sobrando')
def _():
    with open(AREA + '/ruim.zip', 'wb') as f:
        f.write(b'PK\x03\x04' + os.urandom(300))
    with open(AREA + '/ruim.tar.gz', 'wb') as f:
        f.write(b'\x1f\x8b' + os.urandom(300))
    with open(AREA + '/coisa.7z', 'wb') as f:
        f.write(b"7z\xbc\xaf'\x1c" + os.urandom(300))
    j = janela(1)
    for nome in ('ruim.zip', 'ruim.tar.gz'):
        avisos.clear()
        j.marcar(AREA + '/' + nome)
        esperar(200)
        j.abrir()
        assert ate(lambda: avisos and not arq.TRABALHOS, 8), f'sem aviso para {nome}'
        assert avisos[-1] == f'Não foi possível expandir “{nome}”: o arquivo está danificado ou incompleto.', avisos
        sem_temporarios()
    velho = arq.motor_7z
    arq.motor_7z = lambda: None
    try:
        avisos.clear()
        j.marcar(AREA + '/coisa.7z')
        esperar(200)
        j.abrir()
        assert ate(lambda: avisos and not arq.TRABALHOS, 8), 'sem aviso para .7z'
        assert '7-Zip precisa estar instalado' in avisos[-1] and 'Ark' in avisos[-1], avisos
        sem_temporarios()
    finally:
        arq.motor_7z = velho
    assert not existe('ruim') and not existe('coisa'), sorted(os.listdir(AREA))


@caso('Expandir .7z (se o 7-Zip está instalado)')
def _():
    if not arq.motor_7z():
        return
    subprocess.run([arq.motor_7z(), 'a', '-bso0', AREA + '/fotos.7z', AREA + '/Projetos', AREA + '/notas.txt'], check=True)
    j = janela(1)
    j.marcar(AREA + '/fotos.7z')
    esperar(200)
    j.abrir()
    expandiu(j, AREA + '/fotos')
    assert sorted(os.listdir(AREA + '/fotos')) == ['Projetos', 'notas.txt'], os.listdir(AREA + '/fotos')


@caso('Trabalho demorado: progresso no rodapé com Parar; parar não deixa parcial nem zip')
def _():
    with open(AREA + '/grande.bin', 'wb') as f:
        for _ in range(48):
            f.write(os.urandom(1 << 20))
    velho = arq.ATRASO_PROGRESSO
    arq.ATRASO_PROGRESSO = 30
    try:
        j = janela(1)
        j.marcar(AREA + '/grande.bin')
        esperar(200)
        j.comprimir()
        assert ate(lambda: j.tarefas.isVisible() and j.tarefas.linhas, 5), 'progresso não apareceu'
        linha = next(iter(j.tarefas.linhas.values()))
        assert linha.rotulo.text() == 'Comprimindo “grande.bin”', linha.rotulo.text()
        assert ate(lambda: linha.barra.maximum() == 100 and linha.barra.value() > 0, 8), 'barra não andou'
        linha.parar.click()
        assert ate(lambda: not arq.TRABALHOS, 8), 'não parou'
        esperar(300)
        assert not j.tarefas.isVisible(), 'progresso continuou visível'
        assert not existe('grande.bin.zip'), 'zip ficou'
        sem_temporarios()
        assert not avisos, avisos
    finally:
        arq.ATRASO_PROGRESSO = velho


@caso('Visualização Rápida de um pacote: lista do conteúdo com nomes e tamanhos')
def _():
    fazer_zip('lista.zip', {'Pasta/': None, 'Pasta/a.txt': 'x' * 2000, 'Pasta/sub/b.png': 'y', '__MACOSX/._a': 'z'})
    j = janela(1)
    j.marcar(AREA + '/lista.zip')
    esperar(200)
    tecla(Qt.Key_Space, alvo=j.visao())
    co = j.olhada.conteudo
    assert ate(lambda: j.olhada.isVisible() and co.currentWidget() is co.pacote, 3), 'não mostrou a lista'
    raiz = co.pacote_lista.topLevelItem(0)
    assert co.pacote_lista.topLevelItemCount() == 1 and raiz.text(0) == 'Pasta' and raiz.isExpanded(), raiz.text(0)
    filhos = sorted((raiz.child(k).text(0), raiz.child(k).text(1)) for k in range(raiz.childCount()))
    assert filhos[0][0] == 'a.txt' and filhos[0][1].startswith('2') and filhos[1] == ('sub', '—'), filhos
    assert '3 itens' in co.pacote_nome.text(), co.pacote_nome.text()   # Pasta/, a.txt, b.png (sem o __MACOSX)
    tecla(Qt.Key_Space, alvo=j.olhada)


@caso('Menu de arquivo num .zip: "Abrir" expande e "Abrir com" continua lá (Ark)')
def _():
    fazer_zip('menu.zip', {'x.txt': '1', 'y.txt': '2'})
    j = janela(1)
    assert ate(lambda: j.modelo.index(AREA + '/menu.zip').isValid(), 3)
    esperar(300)
    m = menu_em(j, AREA + '/menu.zip')
    assert T(m)[:2] == ['Abrir', ['Abrir com', ['Kate (padrão)', '—', 'Vim', '—', 'Outro…']]], T(m)[:2]
    achar(m, 'Abrir').trigger()
    expandiu(j, AREA + '/menu')


@caso('Linha de comando --expandir (Mesa, navegador): expande ao lado e termina')
def _():
    fazer_zip('baixado.zip', {'um.txt': '1', 'dois.txt': '2'})
    app.setQuitOnLastWindowClosed(True)
    try:
        assert arq.expandir_cli([AREA + '/baixado.zip']) == 0
    finally:
        app.setQuitOnLastWindowClosed(True)
    assert sorted(os.listdir(AREA + '/baixado')) == ['dois.txt', 'um.txt'], sorted(os.listdir(AREA))
    assert arq.expandir_cli([AREA + '/notas.txt']) == 2


# ------------------------------------------------------------------ execução

if __name__ == '__main__':
    filtro = os.environ.get('SO', '')
    for t in TESTES:
        if filtro in t.nome:
            t()
    falhas = [r for r in resultados if r[0] != 'OK']
    for st, nome, det in resultados:
        print(f'{st:5} {nome}' + (f'\n        → {det}' if det else ''))
    print(f'== Arquivos: {len(resultados) - len(falhas)}/{len(resultados)} OK')
    shutil.rmtree(BASE, ignore_errors=True)
    sys.exit(1 if falhas else 0)
