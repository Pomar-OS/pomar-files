#!/usr/bin/python3
"""Arquivos: gerenciador no estilo do Finder, com colunas e prévia na barra de espaço.

Copiar, mover, lixeira e propriedades são feitos pelo KDE (kioclient5), que já
trata progresso, conflitos e erros. Este programa nunca apaga em definitivo.
"""
import html
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import zipfile
import zlib
from pathlib import Path
from urllib.parse import quote, unquote

try:
    import marca                      # comum/marca.py: nomes da marca ativa (Pomar, ou o pacote instalado)
except ImportError:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comum'))
    import marca
try:
    import som                        # comum/som.py: sons do sistema (Ajustes ▸ Som)
except ImportError:
    som = None
try:
    import dock_emblema               # comum/dock_emblema.py: selo e barra de progresso no ícone da Dock
except ImportError:
    try:
        sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comum'))
        import dock_emblema
    except ImportError:
        dock_emblema = None
from PyQt5.QtCore import (QDir, QEvent, QFileInfo, QLocale, QMimeData, QMimeDatabase,
                          QObject, QPoint, QPointF, QProcess, QRectF, QRunnable, QSettings, QSize, QStandardPaths,
                          QMarginsF, QSizeF, QStorageInfo, Qt, QThread, QThreadPool, QTimer, QUrl, Q_CLASSINFO, pyqtSignal, pyqtSlot)
from PyQt5.QtDBus import QDBusAbstractAdaptor, QDBusConnection
from PyQt5.QtGui import (QColor, QIcon, QImage, QImageReader, QKeySequence, QPageSize, QPainter, QPdfWriter, QPen,
                         QPixmap, QTransform)
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
from PyQt5.QtMultimediaWidgets import QVideoWidget
from PyQt5.QtWidgets import (QAbstractButton, QAbstractItemView, QAction, QActionGroup, QApplication, QColumnView, QFileIconProvider,
                             QFileSystemModel, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                             QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QScrollArea, QSizePolicy, QSlider,
                             QSplitter, QStackedWidget, QStyledItemDelegate, QToolBar, QTreeView, QVBoxLayout, QWidget,
                             QHBoxLayout, QInputDialog, QPushButton, QDialog, QFormLayout, QCheckBox,
                             QDialogButtonBox, QProgressBar, QTreeWidget, QTreeWidgetItem, QHeaderView)

MIMES = QMimeDatabase()
LOCAL = QLocale()
ICONES, LISTA, COLUNAS = range(3)
CASA = str(Path.home())
CORTE = 'application/x-kde-cutselection'
LIXO = 'trash:/'


def pasta(local):
    return QStandardPaths.writableLocation(local)


def _carregar_servidores():
    """Conectar ao Servidor e Rede vêm do macbook-servidores; sem ele, o app Arquivos segue sem essas partes."""
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    aqui = os.path.dirname(os.path.abspath(__file__))
    for c in (os.environ.get('MACBOOK_SERVIDORES'), '/usr/local/bin/macbook-servidores',
              os.path.join(aqui, '..', 'servidores', 'servidores.py')):
        if c and os.path.isfile(c):
            try:
                ld = SourceFileLoader('servidores', c)
                m = module_from_spec(spec_from_loader('servidores', ld))
                ld.exec_module(m)
                return m
            except Exception:  # noqa: BLE001 - um módulo quebrado não pode derrubar o Finder
                traceback.print_exc()
    return None


SERV = _carregar_servidores()


def _carregar_macmenu():
    """Menus no estilo do Mac (comum/macmenu.py), instalado no Python ou ao lado deste arquivo."""
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    aqui = os.path.dirname(os.path.abspath(__file__))
    for c in (os.environ.get('MACBOOK_MACMENU'), os.path.join(aqui, '..', 'comum', 'macmenu.py'),
              os.path.join(aqui, 'macmenu.py')):
        if c and os.path.isfile(c):
            ld = SourceFileLoader('macmenu', c)
            m = module_from_spec(spec_from_loader('macmenu', ld))
            ld.exec_module(m)
            sys.modules.setdefault('macmenu', m)
            return m
    import macmenu as m  # /usr/local/lib/python3/dist-packages
    return m


macmenu = _carregar_macmenu()


ESPECIAIS = [
    ('Início', CASA, 'user-home'),
    ('Mesa', pasta(QStandardPaths.DesktopLocation), 'user-desktop'),
    ('Documentos', pasta(QStandardPaths.DocumentsLocation), 'folder-documents'),
    ('Downloads', pasta(QStandardPaths.DownloadLocation), 'folder-download'),
    ('Imagens', pasta(QStandardPaths.PicturesLocation), 'folder-pictures'),
    ('Música', pasta(QStandardPaths.MusicLocation), 'folder-music'),
    ('Vídeos', pasta(QStandardPaths.MoviesLocation), 'folder-videos'),
]


def tipo(caminho):
    return MIMES.mimeTypeForFile(caminho)


def executar(*args):
    r = QProcess.startDetached(args[0], list(args[1:]))
    return r[0] if isinstance(r, tuple) else r


def kio(operacao, *caminhos):
    """Delega ao KDE. Os caminhos viram URLs para aceitar qualquer nome de arquivo."""
    if operacao == 'move' and caminhos and caminhos[-1] == LIXO and som is not None:
        som.tocar('trash-move')             # como o Finder ao mover para a Lixeira
    return executar('kioclient5', operacao, *[c if '://' in c or c == 'trash:/' else QUrl.fromLocalFile(c).toString(QUrl.FullyEncoded) for c in caminhos])


# ---------------------------------------------------------------- lixeira

def lixeiras():
    """Pastas de lixeira do usuário: a do início e as dos discos montados."""
    dados = os.environ.get('XDG_DATA_HOME') or os.path.join(CASA, '.local', 'share')
    r = [(os.path.join(dados, 'Trash'), '')]
    for v in QStorageInfo.mountedVolumes():
        raiz = v.rootPath()
        if raiz.startswith(('/media/', '/run/media/', '/mnt/')):
            r += [(os.path.join(raiz, f'.Trash-{os.getuid()}'), raiz), (os.path.join(raiz, '.Trash', str(os.getuid())), raiz)]
    return [(d, raiz) for d, raiz in r if os.path.isdir(os.path.join(d, 'info'))]


def itens_lixeira():
    """[(arquivo na lixeira, .trashinfo, caminho original, data)], mais recentes primeiro."""
    r = []
    for d, raiz in lixeiras():
        for n in os.listdir(os.path.join(d, 'info')):
            if not n.endswith('.trashinfo'):
                continue
            info, orig, data = os.path.join(d, 'info', n), '', ''
            try:
                for linha in open(info, encoding='utf-8', errors='replace'):
                    if linha.startswith('Path='):
                        orig = unquote(linha[5:].strip())
                    elif linha.startswith('DeletionDate='):
                        data = linha[13:].strip()
            except OSError:
                continue
            arq = os.path.join(d, 'files', n[:-len('.trashinfo')])
            if orig and os.path.lexists(arq):
                r.append((arq, info, orig if orig.startswith('/') else os.path.join(raiz, orig), data))
    return sorted(r, key=lambda x: x[3], reverse=True)


def url_na_lixeira(arq):
    """URL trash:/ do item, quando ele está na Lixeira do início (no KIO, a lixeira 0). Senão, None."""
    dados = os.environ.get('XDG_DATA_HOME') or os.path.join(CASA, '.local', 'share')
    if os.path.realpath(os.path.dirname(os.path.dirname(arq))) != os.path.realpath(os.path.join(dados, 'Trash')):
        return None
    u = QUrl()
    u.setScheme('trash')
    u.setPath('/0-' + os.path.basename(arq))
    return u.toString(QUrl.FullyEncoded)


def kio_agora(operacao, *caminhos, espera=600):
    """Como kio(), mas espera o KIO terminar (Colocar de Volta e Desfazer precisam do resultado)."""
    urls = [c if re.match(r'[a-z][a-z0-9+.-]*:', c) else QUrl.fromLocalFile(c).toString(QUrl.FullyEncoded) for c in caminhos]
    try:
        r = subprocess.run(['kioclient5', '--noninteractive', operacao, *urls], capture_output=True, text=True,
                           timeout=espera)
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return None if r.returncode == 0 else (r.stderr.strip().splitlines() or [f'kioclient5 saiu com {r.returncode}'])[-1]


def restaurar(arq, info, orig):
    """Põe de volta pelo KIO (como o "Restaurar" do Dolphin). Devolve None ou o motivo da falha."""
    if os.path.lexists(orig):
        return f'Já existe um item chamado “{os.path.basename(orig)}” em {os.path.dirname(orig)}.'
    try:
        os.makedirs(os.path.dirname(orig), exist_ok=True)
    except OSError as e:
        return e.strerror or str(e)
    url = url_na_lixeira(arq)
    erro = kio_agora('move', url or arq, orig)   # da lixeira 0 o KIO apaga o .trashinfo e o cache de tamanhos
    if not os.path.lexists(orig):
        return erro or f'Não foi possível pôr de volta “{os.path.basename(orig)}”.'
    if os.path.exists(info) and not os.path.lexists(arq):  # lixeira de um disco externo: o .trashinfo fica conosco
        try:
            os.remove(info)
        except OSError:
            pass
    return None


def apagar_da_lixeira(arq, info):
    """Exclusão definitiva, só de itens que já estão na lixeira e só a pedido do usuário."""
    if os.path.isdir(arq) and not os.path.islink(arq):
        shutil.rmtree(arq, ignore_errors=True)
    elif os.path.lexists(arq):
        os.remove(arq)
    if os.path.exists(info):
        os.remove(info)
    tam = os.path.join(os.path.dirname(os.path.dirname(info)), 'directorysizes')
    if os.path.exists(tam):  # cache de tamanhos do KDE
        nome = quote(os.path.basename(arq))
        linhas = [l for l in open(tam, encoding='utf-8', errors='replace') if l.split(' ')[-1].strip() != nome]
        open(tam, 'w', encoding='utf-8').writelines(linhas)


# ---------------------------------------------------------------- ações do menu de contexto (sem janela)

def nome_livre(d, c, sufixo='cópia'):
    """"nome cópia.ext", "nome cópia 2.ext"… (o mesmo para "atalho"), como no Finder."""
    b, e = (os.path.basename(c), '') if os.path.isdir(c) else os.path.splitext(os.path.basename(c))
    b = re.sub(rf' {sufixo}( \d+)?$', '', b)  # duplicar "x cópia" dá "x cópia 2"
    novo, n = f'{b} {sufixo}{e}', 2
    while os.path.lexists(os.path.join(d, novo)):
        novo, n = f'{b} {sufixo} {n}{e}', n + 1
    return os.path.join(d, novo)


def nome_sem_conflito(d, base, ext=''):
    alvo, n = os.path.join(d, base + ext), 2
    while os.path.lexists(alvo):
        alvo, n = os.path.join(d, f'{base} {n}{ext}'), n + 1
    return alvo


def duplicar(caminhos):
    novos = []
    for c in caminhos:
        novo = nome_livre(os.path.dirname(c), c)
        kio('copy', c, novo)
        novos.append(novo)
    return novos


def criar_atalhos(caminhos):
    """O "Criar Atalho" do Finder: um link simbólico "nome atalho" ao lado do original."""
    novos = []
    for c in caminhos:
        novo = nome_livre(os.path.dirname(c), c, 'atalho')
        try:
            os.symlink(c, novo)
            novos.append(novo)
        except OSError:
            pass
    return novos


# ---------------------------------------------------------------- pacotes: comprimir e expandir, como o Finder
# O app Arquivos faz o papel do Utilitário de Compactação do Mac, sem janela própria: "Comprimir" cria um .zip ao lado
# dos itens e abrir um pacote o expande ao lado dele. Motores invisíveis: zip e tar pelo próprio Python (sempre
# presente); 7z, rar e zip com AES pelo 7-Zip (`7z`), se instalado. O Ark continua só no "Abrir com".
# Tudo roda numa thread (a janela não trava); trabalhos demorados mostram o progresso no rodapé da janela.

TRABALHOS = []  # trabalhos em andamento (a linha de comando espera por eles)
ATRASO_PROGRESSO = 600  # ms: trabalhos mais rápidos que isso não mostram progresso nenhum
EXT_TAR = ('.tar.gz', '.tgz', '.tar.xz', '.txz', '.tar.bz2', '.tbz2', '.tbz', '.tar')
EXT_PACOTE = EXT_TAR + ('.zip', '.7z', '.rar')
IGNORAR = {'__MACOSX', '.DS_Store'}  # resíduos que o Mac põe nos zips
UMASK = os.umask(0o022)
os.umask(UMASK)


def extensao_pacote(c):
    """'.tar.gz', '.zip'… ou '' se o nome não é de um pacote que o app Arquivos expande."""
    n = os.path.basename(c).lower()
    return next((e for e in EXT_PACOTE if n.endswith(e) and len(n) > len(e)), '')


def eh_pacote(c):
    return bool(extensao_pacote(c)) and os.path.isfile(c)


def nome_base_pacote(c):
    n, e = os.path.basename(c), extensao_pacote(c)
    return n[:-len(e)] if e else n


def motor_7z():
    return next((w for w in (shutil.which(x) for x in ('7z', '7zz', '7za')) if w), None)


def _seguro(nome):
    """Partes de um caminho de dentro do pacote sem '..' nem raiz: nada sai da pasta de destino."""
    return [p for p in nome.replace('\\', '/').split('/') if p not in ('', '.', '..')]


def _nome_zip(zi):
    """Nomes de zips feitos no Windows (sem a marca de UTF-8) vêm em cp437 pelo Python: tenta UTF-8, depois cp850."""
    if zi.flag_bits & 0x800:
        return zi.filename
    try:
        b = zi.filename.encode('cp437')
    except UnicodeEncodeError:
        return zi.filename
    for cod in ('utf-8', 'cp850'):
        try:
            return b.decode(cod)
        except UnicodeDecodeError:
            pass
    return zi.filename


def texto_erro_disco(e):
    """OSError em português claro."""
    import errno
    return {errno.ENOSPC: 'não há espaço suficiente no disco.',
            errno.EDQUOT: 'não há espaço suficiente no disco.',
            errno.EACCES: 'você não tem permissão para gravar nesta pasta.',
            errno.EPERM: 'você não tem permissão para gravar nesta pasta.',
            errno.EROFS: 'o disco é somente para leitura.',
            errno.ENAMETOOLONG: 'há um nome longo demais para este disco.',
            errno.ENOENT: 'o arquivo não foi encontrado.'}.get(e.errno, (e.strerror or str(e)).rstrip('.') + '.')


DANIFICADO = 'o arquivo está danificado ou incompleto.'


class ErroPacote(Exception):
    """codigo: 'senha' (pedir), 'senha-errada', 'motor' (falta o 7-Zip), 'cancelado' ou '' (texto pronto)."""

    def __init__(self, texto, codigo=''):
        super().__init__(texto)
        self.texto, self.codigo = texto, codigo


class Tarefa(QThread):
    """Um trabalho em segundo plano. Ao terminar, `resultado` = (caminho, erro em português, código)."""
    progresso = pyqtSignal(int)  # 0–100, ou -1 sem estimativa

    def __init__(self, titulo):
        super().__init__()
        self.titulo, self.parar, self._ultimo, self.resultado = titulo, False, -2, ('', '', '')

    def cancelar(self):
        self.parar = True

    def conferir(self):
        if self.parar:
            raise ErroPacote('', 'cancelado')

    def avancar(self, feito, total):
        p = min(100, int(feito * 100 / total)) if total > 0 else -1
        if p != self._ultimo:
            self._ultimo = p
            self.progresso.emit(p)


class Compactar(Tarefa):
    """Comprime em zip (deflate), escrevendo num ".nome.zip.parcial" que só vira o .zip no fim."""

    def __init__(self, caminhos, alvo):
        super().__init__(f'Comprimindo “{os.path.basename(caminhos[0])}”' if len(caminhos) == 1
                         else f'Comprimindo {len(caminhos)} itens')
        self.caminhos, self.alvo = caminhos, alvo

    def _itens(self):
        base = os.path.dirname(self.caminhos[0])
        r = []
        for c in self.caminhos:
            if os.path.isdir(c) and not os.path.islink(c):
                for pasta_, subs, arqs in os.walk(c):  # não segue links de pasta (evita laços)
                    if not subs and not arqs:
                        r.append((pasta_, os.path.relpath(pasta_, base), True))
                    for a in arqs:
                        f = os.path.join(pasta_, a)
                        if os.path.isfile(f):
                            r.append((f, os.path.relpath(f, base), False))
            elif os.path.isfile(c):
                r.append((c, os.path.relpath(c, base) if c.startswith(base + '/') else os.path.basename(c), False))
        return r

    def run(self):
        tmp = os.path.join(os.path.dirname(self.alvo), f'.{os.path.basename(self.alvo)}.parcial')
        try:
            itens = self._itens()
            total = sum(os.path.getsize(f) for f, _, d in itens if not d) or 1
            feito = 0
            with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for f, arco, eh_dir in itens:
                    self.conferir()
                    if eh_dir:
                        z.write(f, arco)
                        continue
                    zi = zipfile.ZipInfo.from_file(f, arco)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    with open(f, 'rb') as src, z.open(zi, 'w', force_zip64=zi.file_size > 0x7fffffff) as dst:
                        while True:
                            bloco = src.read(1 << 20)
                            if not bloco:
                                break
                            dst.write(bloco)
                            feito += len(bloco)
                            self.avancar(feito, total)
                            self.conferir()
            os.replace(tmp, self.alvo)
            self.resultado = (self.alvo, '', '')
        except ErroPacote as e:
            self.resultado = ('', e.texto, e.codigo)
        except OSError as e:
            self.resultado = ('', texto_erro_disco(e), '')
        except (zipfile.BadZipFile, ValueError) as e:
            self.resultado = ('', str(e), '')
        if not self.resultado[0] and os.path.exists(tmp):
            os.remove(tmp)  # o parcial é nosso (nunca um arquivo do usuário)


class Expandir(Tarefa):
    """Expande um pacote ao lado dele, como o Mac: um único item no topo sai direto ("nome" ou "nome 2" se
    já existe); vários vão para a pasta "nome do pacote". Trabalha numa pasta oculta temporária na mesma pasta,
    que vira o resultado no fim (nada pela metade aparece). A senha fica só na memória, nunca em log nem disco."""

    def __init__(self, pacote, senha=None):
        super().__init__(f'Expandindo “{os.path.basename(pacote)}”')
        self.pacote, self.senha = pacote, senha

    def run(self):
        d = os.path.dirname(self.pacote)
        try:
            tmp = tempfile.mkdtemp(prefix='.' + nome_base_pacote(self.pacote)[:40] + '.', suffix='.expandindo', dir=d)
        except OSError as e:
            self.resultado = ('', texto_erro_disco(e), '')
            return
        try:
            ext = extensao_pacote(self.pacote)
            if ext == '.zip':
                self._zip(tmp)
            elif ext in EXT_TAR:
                self._tar(tmp)
            else:
                self._7z(tmp)
            self.resultado = (self._finalizar(tmp, d), '', '')
        except ErroPacote as e:
            self.resultado = ('', e.texto, e.codigo)
        except OSError as e:
            self.resultado = ('', texto_erro_disco(e), '')
        except (zipfile.BadZipFile, tarfile.TarError, EOFError, zlib.error, lzma.LZMAError, ValueError, OverflowError):
            self.resultado = ('', DANIFICADO, '')
        finally:
            self.senha = None
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)  # só a pasta temporária que esta tarefa criou

    def _finalizar(self, tmp, d):
        itens = os.listdir(tmp)
        if not itens:
            raise ErroPacote('o arquivo está vazio.')
        if len(itens) == 1:
            src = os.path.join(tmp, itens[0])
            b, e = (itens[0], '') if os.path.isdir(src) else os.path.splitext(itens[0])
            alvo = nome_sem_conflito(d, b, e)
            os.rename(src, alvo)
            return alvo
        alvo = nome_sem_conflito(d, nome_base_pacote(self.pacote))
        os.chmod(tmp, 0o777 & ~UMASK)  # o mkdtemp cria com 0700
        os.rename(tmp, alvo)
        return alvo

    def _zip(self, tmp):
        with zipfile.ZipFile(self.pacote) as z:
            infos = z.infolist()
            cifrado = any(zi.flag_bits & 1 for zi in infos)
            estranho = any(zi.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2,
                                                    zipfile.ZIP_LZMA) for zi in infos)   # 99 = AES
            if estranho or (cifrado and motor_7z()):
                return self._7z(tmp, 'zip com esta criptografia' if cifrado else 'zip com esta compressão')
            if cifrado and not self.senha:
                raise ErroPacote('', 'senha')
            senha = self.senha.encode('utf-8') if self.senha else None
            total, feito = sum(zi.file_size for zi in infos) or 1, 0
            for zi in infos:
                self.conferir()
                partes = _seguro(_nome_zip(zi))
                if not partes or partes[0] in IGNORAR or partes[-1] in IGNORAR:
                    continue
                alvo = os.path.join(tmp, *partes)
                if zi.is_dir():
                    os.makedirs(alvo, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(alvo), exist_ok=True)
                try:
                    with z.open(zi, pwd=senha) as src, open(alvo, 'wb') as dst:
                        while True:
                            bloco = src.read(1 << 20)
                            if not bloco:
                                break
                            dst.write(bloco)
                            feito += len(bloco)
                            self.avancar(feito, total)
                            self.conferir()
                except RuntimeError as e:   # "Bad password for file"
                    if cifrado:
                        raise ErroPacote('', 'senha-errada')
                    raise ErroPacote(str(e))
                except zipfile.BadZipFile:
                    if cifrado:             # a conferência rápida da senha às vezes passa; o CRC não
                        raise ErroPacote('', 'senha-errada')
                    raise
                modo = (zi.external_attr >> 16) & 0o777
                if zi.create_system == 3 and modo & 0o111:
                    os.chmod(alvo, 0o777 & ~UMASK)
                try:
                    t = time.mktime(zi.date_time + (0, 0, -1))
                    os.utime(alvo, (t, t))
                except (OverflowError, ValueError, OSError):
                    pass

    def _tar(self, tmp):
        tam = os.path.getsize(self.pacote) or 1
        with open(self.pacote, 'rb') as bruto, tarfile.open(fileobj=bruto, mode='r:*') as t:
            for m in t:
                self.conferir()
                partes = _seguro(m.name)
                if not partes or partes[0] in IGNORAR or partes[-1] in IGNORAR:
                    continue
                try:
                    t.extract(m, tmp, filter='data')   # o filtro barra links para fora, dispositivos e afins
                except tarfile.FilterError:
                    continue
                self.avancar(bruto.tell(), tam)

    def _7z(self, tmp, oque=None):
        exe = motor_7z()
        if not exe:
            oque = oque or f'arquivos {extensao_pacote(self.pacote)}'
            raise ErroPacote(f'para expandir {oque}, o 7-Zip precisa estar instalado. '
                             f'Você pode usar “Abrir com ▸ Ark”.', 'motor')
        args = [exe, 'x', '-y', '-bso0', '-bsp1', '-bse1', '-o' + tmp, '-xr!__MACOSX', '-xr!.DS_Store']
        if not self.senha:
            args.append('-p')       # sem senha: o 7z falha (e a gente pergunta) em vez de esperar no terminal
        args += ['--', self.pacote]
        env = dict(os.environ, LC_ALL='C')
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        try:
            if self.senha:
                p.stdin.write(self.senha.encode('utf-8') + b'\n')   # pela entrada: a senha não aparece no `ps`
            p.stdin.close()
        except OSError:
            pass
        saida = b''
        while True:
            bloco = p.stdout.read1(4096) if hasattr(p.stdout, 'read1') else p.stdout.read(4096)
            if not bloco:
                break
            saida = (saida + bloco)[-16384:]
            pc = re.findall(rb'(\d+)%', bloco)
            if pc:
                self.avancar(int(pc[-1]), 100)
            if self.parar:
                p.terminate()
        rc = p.wait()
        self.conferir()
        if rc == 0:
            return
        t = saida.decode('utf-8', 'replace')
        if 'Wrong password' in t or 'Cannot open encrypted archive' in t:
            raise ErroPacote('', 'senha-errada' if self.senha else 'senha')
        if 'not enough space' in t or 'No space left' in t:
            raise ErroPacote(texto_erro_disco(OSError(28, '')))
        if 'Unsupported Method' in t or 'Unsupported' in t:
            raise ErroPacote('este formato não é aceito pelo 7-Zip instalado (para rar, instale o 7zip-rar). '
                             'Você pode usar “Abrir com ▸ Ark”.', 'motor')
        raise ErroPacote(DANIFICADO)


def listar_pacote(c, limite=3000, tempo=1.5):
    """O conteúdo para a Visualização Rápida: {'itens': [(caminho, tamanho, é_pasta)], 'total', 'bytes',
    'senha' (cifrado), 'mais' (lista cortada)}. Nunca expande nada; para no limite de itens ou de tempo."""
    r = {'itens': [], 'total': 0, 'bytes': 0, 'senha': False, 'mais': False}
    ext, fim = extensao_pacote(c), time.time() + tempo

    def por(nome, tam, pasta_):
        partes = _seguro(nome)
        if not partes or partes[0] in IGNORAR or partes[-1] in IGNORAR:
            return
        r['total'] += 1
        r['bytes'] += tam
        if len(r['itens']) < limite:
            r['itens'].append(('/'.join(partes), tam, pasta_))
        else:
            r['mais'] = True
    if ext == '.zip':
        with zipfile.ZipFile(c) as z:
            for zi in z.infolist():
                r['senha'] |= bool(zi.flag_bits & 1)
                por(_nome_zip(zi), zi.file_size, zi.is_dir())
    elif ext in EXT_TAR:
        with tarfile.open(c, 'r:*') as t:
            for m in t:
                por(m.name, m.size if m.isfile() else 0, m.isdir())
                if time.time() > fim:
                    r['mais'] = True
                    break
    else:
        exe = motor_7z()
        if not exe:
            raise ErroPacote('', 'motor')
        p = subprocess.run([exe, 'l', '-slt', '-p', '-ba', '--', c], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=6, env=dict(os.environ, LC_ALL='C'))
        t = p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')
        if 'Cannot open encrypted archive' in t:
            r['senha'] = True
            return r
        for bloco in t.split('\n\n'):
            k = dict(x.split(' = ', 1) for x in bloco.splitlines() if ' = ' in x)
            if 'Path' in k:
                r['senha'] |= k.get('Encrypted') == '+'
                por(k['Path'], int(k.get('Size') or 0), k.get('Folder') == '+' or 'D' in k.get('Attributes', '')[:1])
    return r


def progresso_na_dock():
    """Barra de progresso no ícone dos Arquivos na Dock: a média dos trabalhos com estimativa, como no Finder."""
    if dock_emblema is None:
        return
    vals = [t._ultimo for t in TRABALHOS if t._ultimo >= 0]
    dock_emblema.progresso('arquivos', (sum(vals) / len(vals) / 100) if TRABALHOS and vals else None)


def rodar(t, dona=None, fim=None):
    """Põe a tarefa para rodar; o progresso aparece depois de ATRASO_PROGRESSO (no rodapé da janela `dona`, ou numa
    janelinha própria); `fim(caminho, erro, código)` roda na thread da tela."""
    TRABALHOS.append(t)
    app = QApplication.instance()
    if app.quitOnLastWindowClosed():   # fechar a última janela não pode matar um trabalho pela metade
        app.setQuitOnLastWindowClosed(False)
        app.setProperty('arquivos-devolver-saida', True)

    def acabou():
        if t in TRABALHOS:
            TRABALHOS.remove(t)
        Progresso.tirar(t)
        progresso_na_dock()
        if fim:
            fim(*t.resultado)
        if not TRABALHOS and app.property('arquivos-devolver-saida'):
            app.setProperty('arquivos-devolver-saida', False)
            app.setQuitOnLastWindowClosed(True)
            if not any(w.isVisible() for w in app.topLevelWidgets() if not isinstance(w, QMenu)):
                QTimer.singleShot(0, app.quit)
    t.finished.connect(acabou)
    t.progresso.connect(lambda _p: progresso_na_dock())
    QTimer.singleShot(ATRASO_PROGRESSO, lambda: t in TRABALHOS and Progresso.mostrar(t, dona))
    t.start()
    return t


def comprimir(caminhos, pronto=None, dona=None):
    """Comprime em "nome.zip" (ou "Arquivo.zip", "Arquivo 2.zip"… para vários) na mesma pasta, em segundo plano.
    pronto(alvo, erro)."""
    if not caminhos:
        return None
    d = os.path.dirname(caminhos[0])
    alvo = nome_sem_conflito(d, os.path.basename(caminhos[0]) if len(caminhos) == 1 else 'Arquivo', '.zip')
    rodar(Compactar(list(caminhos), alvo), dona,
          lambda a, erro, cod: pronto and cod != 'cancelado' and pronto(a, erro))
    return alvo


def expandir(pacotes, dona=None, pronto=None, senha=None):
    """Expande cada pacote ao lado dele; pede a senha (folha na janela) quando precisa. pronto(resultado)."""
    for p in pacotes:
        def fim(res, erro, cod, p=p):
            viva = dona if dona in Janela.abertas else None
            if cod in ('senha', 'senha-errada'):
                s = pedir_senha(viva, p, cod == 'senha-errada')
                if s:
                    expandir([p], dona, pronto, s)
            elif cod == 'cancelado':
                return
            elif erro:
                QMessageBox.warning(viva, marca.nome('arquivos'), f'Não foi possível expandir “{os.path.basename(p)}”: {erro}')
            elif pronto:
                pronto(res)
        rodar(Expandir(p, senha), dona, fim)
        senha = None


class Cadeado(QWidget):
    """O cadeado desenhado da folha de senha."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(48, 56)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cor = self.palette().text().color()
        p.setPen(QPen(cor, 5, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(11, 4, 26, 30), 0, 180 * 16)
        p.drawLine(QPointF(11, 19), QPointF(11, 26))
        p.drawLine(QPointF(37, 19), QPointF(37, 26))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#d9a521'))
        p.drawRoundedRect(QRectF(4, 24, 40, 30), 7, 7)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawEllipse(QPointF(24, 36), 4, 4)
        p.drawRect(QRectF(22.5, 38, 3, 8))


class FolhaSenha(QDialog):
    """A folha do Mac que desce do topo da janela pedindo a senha do pacote. A senha não é guardada."""

    def __init__(self, pai, pacote, errada=False):
        super().__init__(pai, (Qt.Dialog | Qt.FramelessWindowHint) if pai else Qt.Dialog)
        self.setWindowTitle(marca.nome('arquivos'))
        self.setWindowModality(Qt.WindowModal if pai else Qt.ApplicationModal)
        self.setMinimumWidth(420)
        g = QHBoxLayout(self)
        g.setContentsMargins(20, 20, 20, 16)
        g.setSpacing(16)
        g.addWidget(Cadeado(), 0, Qt.AlignTop)
        col = QVBoxLayout()
        t = QLabel(f'“{os.path.basename(pacote)}” está protegido por senha.', wordWrap=True)
        f = t.font()
        f.setBold(True)
        t.setFont(f)
        self.aviso = QLabel('Senha incorreta. Tente de novo.' if errada else 'Digite a senha para expandir o arquivo.',
                            wordWrap=True)
        if errada:
            self.aviso.setStyleSheet('color: #d70015;')
        self.campo = QLineEdit(echoMode=QLineEdit.Password, placeholderText='Senha')
        self.campo.setMinimumWidth(260)
        b = QHBoxLayout()   # como no Mac: Cancelar à esquerda do botão principal, sem ícones
        b.addStretch(1)
        cancelar, ok = QPushButton('Cancelar'), QPushButton('Expandir', default=True)
        for x in (cancelar, ok):
            x.setMinimumWidth(96)
            b.addWidget(x)
        cancelar.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)
        for w in (t, self.aviso, self.campo):
            col.addWidget(w)
        col.addSpacing(6)
        col.addLayout(b)
        g.addLayout(col, 1)

    def showEvent(self, e):
        super().showEvent(e)
        pai = self.parentWidget()
        if pai:   # como a folha do Mac: presa ao topo da janela, no meio
            w = pai.window()
            topo = w.mapToGlobal(QPoint(0, 0)).y() + (w.menuWidget().height() if hasattr(w, 'menuWidget') and w.menuWidget() else 0)
            barra = next(iter(w.findChildren(QToolBar)), None) if isinstance(w, QMainWindow) else None
            topo += barra.height() if barra else 0
            self.move(w.mapToGlobal(QPoint(0, 0)).x() + (w.width() - self.width()) // 2, topo)
        self.campo.setFocus()

    def paintEvent(self, _):
        if not self.parentWidget():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), self.palette().window().color())
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setPen(QPen(self.palette().mid().color(), 1))
        p.drawRect(QRectF(self.rect()).adjusted(0.5, -1, -0.5, -0.5))

    def senha(self):
        return self.campo.text()


def pedir_senha(pai, pacote, errada=False):
    """A senha digitada, ou None se cancelou. (Os testes trocam esta função.)"""
    f = FolhaSenha(pai, pacote, errada)
    try:
        return f.senha() if f.exec_() == QDialog.Accepted and f.senha() else None
    finally:
        f.campo.clear()
        f.deleteLater()


class BotaoParar(QAbstractButton):
    """O "x" num círculo cinza do progresso do Finder."""

    def __init__(self):
        super().__init__(cursor=Qt.PointingHandCursor, toolTip='Parar')
        self.setFixedSize(16, 16)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = self.palette().text().color()
        c.setAlpha(150 if self.underMouse() else 95)
        p.setBrush(c)
        p.drawEllipse(QRectF(0.5, 0.5, 15, 15))
        p.setPen(QPen(self.palette().base().color(), 1.6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(5.2, 5.2), QPointF(10.8, 10.8))
        p.drawLine(QPointF(10.8, 5.2), QPointF(5.2, 10.8))

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class LinhaTarefa(QWidget):
    """Título, barra fina e o botão de parar de um trabalho."""

    def __init__(self, t, largura=150):
        super().__init__()
        self.t = t
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(8)
        self.rotulo = QLabel(t.titulo)
        f = self.rotulo.font()
        f.setPointSizeF(f.pointSizeF() * 0.92)
        self.rotulo.setFont(f)
        self.barra = QProgressBar(textVisible=False, maximum=100)
        self.barra.setFixedSize(largura, 6)
        self.barra.setRange(0, 0)   # vai e vem até a primeira estimativa
        self.parar = BotaoParar()
        self.parar.clicked.connect(t.cancelar)
        for w in (self.rotulo, self.barra, self.parar):
            h.addWidget(w)
        t.progresso.connect(self.avancou)

    def avancou(self, p):
        if p < 0:
            self.barra.setRange(0, 0)
        else:
            self.barra.setRange(0, 100)
            self.barra.setValue(p)


class Progresso(QWidget):
    """Lista dos trabalhos em andamento: no rodapé de uma janela do app Arquivos ou, sem janela (Mesa, linha de
    comando), numa janelinha própria como a do Utilitário de Compactação do Mac."""
    solta = None

    def __init__(self, avulsa=False):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint) if avulsa else super().__init__()
        self.avulsa = avulsa
        self.linhas = {}
        self.caixa = QVBoxLayout(self)
        self.caixa.setContentsMargins(*((16, 14, 16, 14) if avulsa else (0, 0, 0, 0)))
        self.caixa.setSpacing(10 if avulsa else 2)
        if avulsa:
            self.setWindowTitle(marca.nome('arquivos'))
            self.setMinimumWidth(420)
        self.hide()

    def adicionar(self, t):
        if t in self.linhas:
            return
        self.linhas[t] = LinhaTarefa(t, 260 if self.avulsa else 150)
        self.caixa.addWidget(self.linhas[t])
        if self.avulsa and not self.isVisible():
            g = QApplication.primaryScreen().availableGeometry()
            self.adjustSize()
            self.move(g.center().x() - self.width() // 2, g.top() + g.height() // 4)
        self.show()

    def remover(self, t):
        w = self.linhas.pop(t, None)
        if w:
            w.hide()
            w.deleteLater()
        if not self.linhas:
            self.hide()
        elif self.avulsa:
            self.adjustSize()

    @staticmethod
    def mostrar(t, dona=None):
        if dona in Janela.abertas:
            dona.tarefas.adicionar(t)
        else:
            Progresso.solta = Progresso.solta or Progresso(True)
            Progresso.solta.adicionar(t)

    @staticmethod
    def tirar(t):
        for p in [Progresso.solta] + [j.tarefas for j in Janela.abertas]:
            if p and t in p.linhas:
                p.remover(t)

    def paintEvent(self, _):
        if self.avulsa:   # o tema deixa as janelas translúcidas; esta precisa de fundo
            p = QPainter(self)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(self.rect(), self.palette().window().color())


def etiquetas_de(c):
    """Etiquetas gravadas pelo KDE (Dolphin/Baloo) no atributo estendido user.xdg.tags."""
    try:
        v = os.getxattr(c, 'user.xdg.tags').decode('utf-8', 'replace')
    except (OSError, AttributeError):
        return []
    return [t.strip() for t in v.split(',') if t.strip()]


def definir_etiquetas(c, nomes):
    try:
        if nomes:
            os.setxattr(c, 'user.xdg.tags', ','.join(nomes).encode())
        elif 'user.xdg.tags' in os.listxattr(c):
            os.removexattr(c, 'user.xdg.tags')
        return True
    except OSError:
        return False  # disco sem atributos estendidos (FAT, alguns servidores)


def alternar_etiqueta(caminhos, nome, ligar):
    """Liga ou desliga uma etiqueta em todos; devolve os que não aceitaram."""
    falhas = []
    for c in caminhos:
        atuais = etiquetas_de(c)
        novas = (atuais + [nome] if nome not in atuais else atuais) if ligar else [t for t in atuais if t != nome]
        if novas != atuais and not definir_etiquetas(c, novas):
            falhas.append(c)
    return falhas


def etiquetas_comuns(caminhos):
    conj = [set(etiquetas_de(c)) for c in caminhos]
    return set.intersection(*conj) if conj else set()


def _gio():
    try:
        import gi
        gi.require_version('Gio', '2.0')
        from gi.repository import Gio
        return Gio
    except (ImportError, ValueError):
        return None


def apps_para(c):
    """[(nome, arquivo .desktop, padrão)] que abrem este tipo, o padrão primeiro (associações do sistema)."""
    Gio = _gio()
    if not Gio:
        return []
    mime = tipo(c).name()
    padrao = Gio.AppInfo.get_default_for_type(mime, False)
    r, nomes, ids = [], set(), set()
    for a in ([padrao] if padrao else []) + list(Gio.AppInfo.get_all_for_type(mime)):
        if a.get_id() in ids or (a is not padrao and not a.should_show()) or a.get_id() == 'arquivos-expandir.desktop':
            continue
        nome = a.get_display_name()
        if nome in nomes:   # o mesmo programa em dois .desktop (Chrome)
            continue
        ids.add(a.get_id())
        nomes.add(nome)
        r.append((nome, a.get_filename(), a is padrao))
    return r


def todos_apps():
    Gio = _gio()
    if not Gio:
        return []
    vistos, r = set(), []
    for a in Gio.AppInfo.get_all():
        if a.should_show() and a.get_display_name() not in vistos and hasattr(a, 'get_filename'):
            vistos.add(a.get_display_name())
            r.append((a.get_display_name(), a.get_filename()))
    return sorted(r, key=lambda x: x[0].casefold())


def abrir_com(desktop, caminhos):
    return executar('gio', 'launch', desktop, *caminhos)


def pode_compartilhar(caminhos):
    return shutil.which('xdg-email') is not None and all(os.path.isfile(c) for c in caminhos)


def compartilhar_por_perto(caminhos):
    """AirDrop/Aparelhos por Perto: a folha do Tossbox (macbook-compartilhar) com os aparelhos por perto."""
    return executar('macbook-compartilhar', *caminhos)


def compartilhar(caminhos):
    """Por e-mail (xdg-email abre o programa de e-mail com os anexos)."""
    args = []
    for c in caminhos:
        args += ['--attach', c]
    return executar('xdg-email', *args)


def eh_imagem(c):
    return os.path.isfile(c) and tipo(c).name().startswith('image/')


def girar_esquerda(caminhos):
    """Gira 90° à esquerda no próprio arquivo (como a Ação Rápida do Finder); devolve os que falharam."""
    falhas = []
    for c in caminhos:
        r = QImageReader(c)
        r.setAutoTransform(True)
        fmt = bytes(r.format()).decode() or None
        img = r.read()
        tmp = os.path.join(os.path.dirname(c), f'.{os.path.basename(c)}.girando')
        if img.isNull() or not img.transformed(QTransform().rotate(-90)).save(tmp, fmt, 95):
            falhas.append(c)
            if os.path.exists(tmp):
                os.remove(tmp)
            continue
        os.replace(tmp, c)
    return falhas


def criar_pdf(caminhos):
    """Junta as imagens num PDF, uma por página, ao lado da primeira. Devolve o PDF (ou None)."""
    imgs = [c for c in caminhos if eh_imagem(c)]
    if not imgs:
        return None
    alvo = nome_sem_conflito(os.path.dirname(imgs[0]), os.path.splitext(os.path.basename(imgs[0]))[0], '.pdf')
    w = QPdfWriter(alvo)
    w.setResolution(72)
    p = None
    for n, c in enumerate(imgs):
        img = ler_imagem(c, QSize(4000, 4000))
        if img.isNull():
            continue
        w.setPageSize(QPageSize(QSizeF(img.width(), img.height()), QPageSize.Point))
        w.setPageMargins(QMarginsF(0, 0, 0, 0))
        if p is None:
            p = QPainter(w)
        elif not w.newPage():
            break
        p.drawImage(p.viewport(), img)
    if p is None:
        w = None
        if os.path.exists(alvo):
            os.remove(alvo)
        return None
    p.end()
    return alvo


def renomear_lote(caminhos, achar, trocar):
    """Renomear… de vários itens: troca um trecho do nome. Devolve [(antigo, novo)] feitos e os erros."""
    feitos, erros = [], []
    for c in caminhos:
        nome = os.path.basename(c)
        if not achar or achar not in nome:
            continue
        novo_nome = nome.replace(achar, trocar)
        novo = os.path.join(os.path.dirname(c), novo_nome)
        if not novo_nome or '/' in novo_nome:
            erros.append(f'Nome inválido: “{novo_nome}”.')
        elif os.path.lexists(novo):
            erros.append(f'O nome “{novo_nome}” já está em uso.')
        else:
            try:
                os.rename(c, novo)
                feitos.append((c, novo))
            except OSError as e:
                erros.append(f'{nome}: {e.strerror}')
    return feitos, erros


def terminal_padrao():
    """O Terminal do Pomar (fork do QTerminal); sem ele, o Konsole de reserva. Os dois aceitam --new-tab e --workdir."""
    return 'macbook-terminal' if shutil.which('macbook-terminal') else 'konsole'


def terminal(pasta_, aba=False):
    return executar(terminal_padrao(), *(['--new-tab'] if aba else []), '--workdir', pasta_)


def copiar_para_area(caminhos, recortar=False):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(c) for c in caminhos])
    m.setText('\n'.join(caminhos))
    m.setData(CORTE, b'1' if recortar else b'0')
    QApplication.clipboard().setMimeData(m)


def itens_na_area():
    m = QApplication.clipboard().mimeData()
    return [c for c in (u.toLocalFile() for u in (m.urls() if m else []) if u.isLocalFile()) if os.path.lexists(c)]


class Contexto:
    """O que muda conforme quem mostra o menu de arquivo. Esta é a versão avulsa (Mesa, linha de
    comando); a janela do Finder tem a sua (ContextoJanela). `delegar`: ações que só são avisadas
    na saída padrão, para quem chamou fazer do seu jeito (ex.: renomear no próprio ícone)."""

    def __init__(self, delegar=()):
        self.delegar = set(delegar)
        self.olhada = None

    def _delegou(self, acao, cs):
        if acao in self.delegar:
            print('\t'.join([acao] + list(cs)), flush=True)
            return True
        return False

    def abrir(self, cs):
        if not self._delegou('abrir', cs):
            pacotes = [c for c in cs if eh_pacote(c)]   # como no Mac: abrir um zip o expande ao lado
            expandir(pacotes, None, lambda r: self.criados([r], 'criar'))
            for c in [c for c in cs if c not in pacotes][:20]:
                kio('exec', c)

    def nova_aba(self, c):
        if not self._delegou('nova_aba', [c]):
            executar('arquivos', c)

    def lixeira(self, cs):
        if not self._delegou('lixeira', cs):
            kio('move', *cs, LIXO)

    def informacoes(self, cs):
        if not self._delegou('informacoes', cs):
            for c in cs[:5]:
                kio('openProperties', c)

    def renomear(self, cs):
        if self._delegou('renomear', cs):
            return
        if len(cs) > 1:
            return dialogo_renomear_lote(None, cs)
        c = cs[0]
        novo, ok = QInputDialog.getText(None, 'Renomear', 'Novo nome:', text=os.path.basename(c))
        novo = novo.strip()
        if ok and novo and novo != os.path.basename(c) and '/' not in novo:
            if os.path.lexists(os.path.join(os.path.dirname(c), novo)):
                QMessageBox.warning(None, 'Renomear', f'O nome “{novo}” já está em uso. Escolha outro nome.')
            else:
                os.rename(c, os.path.join(os.path.dirname(c), novo))

    def olhar(self, cs):
        if self._delegou('olhar', cs):
            return
        self.olhada = self.olhada or Olhada(None)
        self.olhada.mostrar(cs[0])

    def copiar(self, cs):
        if not self._delegou('copiar', cs):
            copiar_para_area(cs)

    def criados(self, cs, acao='copiar'):
        self._delegou('criados', cs)

    def comprimido(self, alvo):
        self.criados([alvo], 'criar')

    def nova_pasta_com(self, cs):
        if self._delegou('nova_pasta_com', cs):
            return
        d = os.path.dirname(cs[0])
        novo = nome_sem_conflito(d, 'Nova Pasta com Itens')
        try:
            os.mkdir(novo)
        except OSError as e:
            return QMessageBox.warning(None, 'Nova Pasta', f'Não foi possível criar a pasta: {e.strerror}')
        kio('move', *cs, novo)
        return novo

    def avisar(self, texto):
        QMessageBox.warning(None, marca.nome('arquivos'), texto)


def dialogo_renomear_lote(pai, cs):
    d = QDialog(pai)
    d.setWindowTitle(f'Renomear {len(cs)} itens')
    f = QFormLayout(d)
    achar, trocar = QLineEdit(), QLineEdit()
    f.addRow('Encontrar:', achar)
    f.addRow('Substituir por:', trocar)
    b = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
    b.button(QDialogButtonBox.Ok).setText('Renomear')
    b.accepted.connect(d.accept)
    b.rejected.connect(d.reject)
    f.addRow(b)
    if d.exec_() != QDialog.Accepted:
        return [], []
    feitos, erros = renomear_lote(cs, achar.text(), trocar.text())
    if erros:
        QMessageBox.warning(pai, 'Renomear', '\n'.join(erros[:5]))
    return feitos, erros


def menu_arquivos(caminhos, ctx=None, pai=None):
    """O menu do botão direito do Finder para um arquivo, uma pasta ou vários itens (sem mostrar)."""
    ctx = ctx or Contexto()
    cs = list(caminhos)
    n, um = len(cs), cs[0]
    pasta_ = os.path.isdir(um)
    gravavel = all(os.access(os.path.dirname(c), os.W_OK) for c in cs)
    m = macmenu.Menu('', pai)

    def zipar():
        comprimir(cs, lambda alvo, erro: ctx.avisar(f'Não foi possível comprimir: {erro}') if erro else ctx.comprimido(alvo),
                  getattr(ctx, 'j', None))

    def etiqueta(nome, ligar):
        if alternar_etiqueta(cs, nome, ligar):
            ctx.avisar('Este disco não guarda etiquetas.')
        atualizar_etiquetas()

    def editar_etiquetas():
        atuais = ', '.join(etiquetas_de(um))
        t, ok = QInputDialog.getText(pai, 'Etiquetas', 'Etiquetas (separadas por vírgula):', text=atuais)
        if ok:
            nomes = [x.strip() for x in t.split(',') if x.strip()]
            if any(not definir_etiquetas(c, nomes) for c in cs):
                ctx.avisar('Este disco não guarda etiquetas.')
            atualizar_etiquetas()

    m.item('Abrir', lambda: ctx.abrir(cs))
    if n == 1:
        if pasta_:
            m.item('Abrir em Nova Aba', lambda: ctx.nova_aba(um))
        else:
            sub = m.submenu('Abrir com')
            apps = apps_para(um)
            for nome, desk, padrao in apps:
                sub.item(nome + (' (padrão)' if padrao else ''), lambda d=desk: abrir_com(d, cs))
                if padrao and len(apps) > 1:
                    sub.separador()
            sub.separador()
            sub.item('Outro…', lambda: escolher_app(pai, cs))
    m.separador()
    m.item('Mover para a Lixeira', lambda: ctx.lixeira(cs), ativo=gravavel)
    m.separador()
    m.item('Obter Informações', lambda: ctx.informacoes(cs))
    m.item('Renomear' if n == 1 else 'Renomear…', lambda: ctx.renomear(cs), ativo=gravavel)
    m.item(f'Comprimir “{os.path.basename(um)}”' if n == 1 else f'Comprimir {n} Itens', zipar, ativo=gravavel)
    m.item('Duplicar', lambda: ctx.criados(duplicar(cs)), ativo=gravavel)
    m.item('Criar Atalho', lambda: ctx.criados(criar_atalhos(cs), 'criar'), ativo=gravavel)
    m.item('Visualização Rápida' if n == 1 else f'Visualização Rápida de {n} Itens', lambda: ctx.olhar(cs))
    m.separador()
    m.item('Copiar' if n == 1 else f'Copiar {n} Itens', lambda: ctx.copiar(cs))
    macmenu.menu_compartilhar(m, cs, compartilhar_por_perto, compartilhar)
    if n > 1:
        m.separador()
        m.item(f'Nova Pasta com Seleção ({n} Itens)', lambda: ctx.nova_pasta_com(cs), ativo=gravavel)
    m.separador()
    m.etiquetas(etiquetas_comuns(cs), etiqueta)
    m.item('Etiquetas…', editar_etiquetas)
    if n == 1:
        m.separador()
        r = m.submenu('Ações Rápidas')
        if eh_imagem(um):
            r.item('Girar para a Esquerda', lambda: girar_esquerda(cs) and ctx.avisar('Não foi possível girar a imagem.'),
                   ativo=os.access(um, os.W_OK))
            r.item('Criar PDF', lambda: ctx.criados([p for p in [criar_pdf(cs)] if p], 'criar'), ativo=gravavel)
            r.separador()
        r.item('Personalizar…', ativo=False)
        s = m.submenu('Serviços')
        if pasta_:
            s.item('Nova Janela do Terminal na Pasta', lambda: terminal(um))
            s.item('Nova Aba do Terminal na Pasta', lambda: terminal(um, True))
            s.separador()
            s.item('Abrir no Dolphin', lambda: executar('dolphin', um))
        else:
            if eh_imagem(um):
                s.item('Definir Imagem como Plano de Fundo', lambda: executar('macbook-fundo', 'aplicar', um))
                s.separador()
            s.item('Mostrar no Dolphin', lambda: executar('dolphin', '--select', um))
    return m


def atualizar_etiquetas():
    """Redesenha as bolinhas das etiquetas nas janelas abertas."""
    for j in Janela.abertas:
        j.visao().viewport().update() if hasattr(j.visao(), 'viewport') else None


def escolher_app(pai, cs):
    apps = todos_apps()
    if not apps:
        return QMessageBox.warning(pai, 'Abrir com', 'Não foi possível listar os aplicativos.')
    nome, ok = QInputDialog.getItem(pai, 'Abrir com', f'Abrir “{os.path.basename(cs[0])}” com:',
                                    [a[0] for a in apps], 0, False)
    if ok:
        abrir_com(dict(apps)[nome], cs)


# ---------------------------------------------------------------- miniaturas

class Avisos(QObject):
    pronta = pyqtSignal(str, QImage)


class Miniatura(QRunnable):
    def __init__(self, caminho, video, avisos, lado=256):
        super().__init__()
        self.caminho, self.video, self.avisos, self.lado = caminho, video, avisos, lado

    def run(self):
        img = QImage()
        try:
            if self.video:
                with tempfile.NamedTemporaryFile(suffix='.png') as t:
                    subprocess.run(['ffmpegthumbnailer', '-i', self.caminho, '-o', t.name, '-s', str(self.lado)],
                                   timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    img = QImage(t.name)
            else:
                img = ler_imagem(self.caminho, QSize(self.lado, self.lado))
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            self.avisos.pronta.emit(self.caminho, img)
        except RuntimeError:
            pass  # janela já fechada


def ler_imagem(caminho, limite):
    r = QImageReader(caminho)
    r.setAutoTransform(True)
    t = r.size()
    if t.isValid() and (t.width() > limite.width() or t.height() > limite.height()):
        r.setScaledSize(t.scaled(limite, Qt.KeepAspectRatio))
    return r.read()


class Icones(QFileIconProvider):
    def __init__(self):
        super().__init__()
        self.mapa = {c: n for _, c, n in ESPECIAIS if c}

    def icon(self, info):
        if isinstance(info, QFileInfo):
            if info.isDir():
                return QIcon.fromTheme(self.mapa.get(info.absoluteFilePath(), 'folder'))
            m = MIMES.mimeTypeForFile(info, QMimeDatabase.MatchExtension)
            i = QIcon.fromTheme(m.iconName(), QIcon.fromTheme(m.genericIconName()))
            if not i.isNull():
                return i
        return super().icon(info)


class Modelo(QFileSystemModel):
    copiado = pyqtSignal(list)
    movido = pyqtSignal(list)
    COLS = ['Nome', 'Tamanho', 'Tipo', 'Data de modificação']

    def __init__(self, pai):
        super().__init__(pai)
        self.provedor = Icones()
        self.setIconProvider(self.provedor)
        self.setReadOnly(False)  # permite renomear; o arrastar passa por dropMimeData abaixo
        self.setFilter(QDir.AllEntries | QDir.NoDotAndDotDot)
        self.setRootPath('/')
        self.minis, self.pedidas = {}, set()
        self.avisos = Avisos()
        self.avisos.pronta.connect(self._chegou)
        self.fila = QThreadPool(self)
        self.fila.setMaxThreadCount(2)

    def headerData(self, s, o, papel=Qt.DisplayRole):
        if o == Qt.Horizontal and papel == Qt.DisplayRole and s < 4:
            return self.COLS[s]
        return super().headerData(s, o, papel)

    def data(self, i, papel=Qt.DisplayRole):
        if papel == Qt.DecorationRole and i.column() == 0:
            c = self.filePath(i)
            info = self.fileInfo(i)
            if info.isFile():
                m = MIMES.mimeTypeForFile(info, QMimeDatabase.MatchExtension).name()
                video = m.startswith('video/')
                if video or (m.startswith('image/') and info.size() < 60_000_000):
                    chave = (c, info.lastModified().toMSecsSinceEpoch())
                    if chave in self.minis:
                        return self.minis[chave]
                    if chave not in self.pedidas:
                        self.pedidas.add(chave)
                        self.fila.start(Miniatura(c, video, self.avisos))
        if papel == Qt.DisplayRole and i.column() == 2 and self.isDir(i):
            return 'Pasta'
        if papel == Qt.DisplayRole and i.column() == 2:
            # descrição do tipo no idioma do sistema ("Arquivo ZIP"), não o "zip File" do QFileSystemModel
            d = MIMES.mimeTypeForFile(self.fileInfo(i), QMimeDatabase.MatchExtension).comment()
            if d:
                return d[:1].upper() + d[1:]
        return super().data(i, papel)

    def _chegou(self, c, img):
        if img.isNull():
            return
        if len(self.minis) > 1500:
            self.minis.clear()
            self.pedidas.clear()
        self.minis[(c, QFileInfo(c).lastModified().toMSecsSinceEpoch())] = QIcon(QPixmap.fromImage(img))
        i = self.index(c)
        if i.isValid():
            self.dataChanged.emit(i, i, [Qt.DecorationRole])

    renomeado = pyqtSignal(str, str)
    recusado = pyqtSignal(str)

    def setData(self, i, valor, papel=Qt.EditRole):
        if papel != Qt.EditRole or not i.isValid():
            return super().setData(i, valor, papel)
        antigo = self.filePath(i)
        novo_nome = str(valor).strip()
        if not novo_nome or novo_nome == os.path.basename(antigo):
            return False
        if '/' in novo_nome:
            self.recusado.emit('O nome não pode conter “/”.')
            return False
        novo = os.path.join(os.path.dirname(antigo), novo_nome)
        if os.path.lexists(novo) and novo.casefold() != antigo.casefold():
            self.recusado.emit(f'O nome “{novo_nome}” já está em uso. Escolha outro nome.')
            return False
        ok = super().setData(i, novo_nome, papel)
        if ok:
            self.renomeado.emit(antigo, novo)
        else:
            self.recusado.emit(f'Não foi possível renomear “{os.path.basename(antigo)}”.')
        return ok

    def supportedDropActions(self):
        return Qt.MoveAction | Qt.CopyAction

    def dropMimeData(self, dados, acao, lin, col, pai):
        destino = self.filePath(pai) if pai.isValid() else ''
        origem = [u.toLocalFile() for u in dados.urls() if u.isLocalFile()]
        origem = [o for o in origem if os.path.dirname(o) != destino and o != destino]
        if not destino or not origem:
            return False
        if acao == Qt.CopyAction:
            kio('copy', *origem, destino)
            self.copiado.emit([os.path.join(destino, os.path.basename(o)) for o in origem])
        else:
            kio('move', *origem, destino)
            self.movido.emit([(o, os.path.join(destino, os.path.basename(o))) for o in origem])
        return False  # quem move é o KDE; a visão não deve remover linhas


# ---------------------------------------------------------------- prévia

class Conteudo(QStackedWidget):
    """Mostra um arquivo: imagem, PDF, texto, áudio, vídeo ou ícone com detalhes."""

    def __init__(self, com_midia):
        super().__init__()
        self.com_midia, self.pix, self.caminho = com_midia, None, None
        self.imagem = QLabel(alignment=Qt.AlignCenter)
        self.imagem.setMinimumSize(80, 80)
        self.imagem.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.texto = QPlainTextEdit(readOnly=True)
        self.texto.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.paginas = QScrollArea(widgetResizable=True, alignment=Qt.AlignHCenter)
        self.ficha = QLabel(alignment=Qt.AlignCenter, wordWrap=True)
        for w in (self.imagem, self.texto, self.paginas, self.ficha):
            w.setFocusPolicy(Qt.NoFocus)
            self.addWidget(w)
        if com_midia:
            self._montar_pacote()
        self.tocador = None
        if com_midia:
            self.tocador = QMediaPlayer(self)
            self.tela = QVideoWidget()
            self.tocador.setVideoOutput(self.tela)
            self.capa = QLabel(alignment=Qt.AlignCenter)
            self.barra = QSlider(Qt.Horizontal, focusPolicy=Qt.NoFocus)
            self.barra.sliderMoved.connect(self.tocador.setPosition)
            self.tocador.durationChanged.connect(self.barra.setMaximum)
            self.tocador.positionChanged.connect(self.barra.setValue)
            self.midia = QWidget()
            cx = QVBoxLayout(self.midia)
            cx.setContentsMargins(0, 0, 0, 8)
            cx.addWidget(self.tela, 1)
            cx.addWidget(self.capa, 1)
            cx.addWidget(self.barra)
            self.addWidget(self.midia)

    def parar(self):
        if self.tocador:
            self.tocador.stop()
            self.tocador.setMedia(QMediaContent())

    def mostrar(self, c):
        self.parar()
        self.caminho, self.pix = c, None
        info = QFileInfo(c)
        nome = tipo(c).name() if info.isFile() else ''
        if nome.startswith('image/'):
            img = ler_imagem(c, QSize(2000, 2000))
            if not img.isNull():
                self.pix = QPixmap.fromImage(img)
                self._ajustar()
                return self.setCurrentWidget(self.imagem)
        elif nome == 'application/pdf' and self._pdf(c):
            return self.setCurrentWidget(self.paginas)
        elif nome.startswith(('audio/', 'video/')) and self.tocador:
            video = nome.startswith('video/')
            self.tela.setVisible(video)
            self.capa.setVisible(not video)
            self.capa.setPixmap(QIcon.fromTheme('audio-x-generic').pixmap(160))
            self.setCurrentWidget(self.midia)
            self.tocador.setMedia(QMediaContent(QUrl.fromLocalFile(c)))
            return self.tocador.play()
        elif self.com_midia and info.isFile() and eh_pacote(c) and self._pacote(c):
            return self.setCurrentWidget(self.pacote)
        elif info.isFile() and tipo(c).inherits('text/plain'):
            try:
                with open(c, 'rb') as f:
                    self.texto.setPlainText(f.read(200_000).decode('utf-8', 'replace'))
                return self.setCurrentWidget(self.texto)
            except OSError:
                pass
        self._detalhes(info)

    def _pdf(self, c):
        n = 8 if self.com_midia else 1
        w = QWidget()
        cx = QVBoxLayout(w)
        with tempfile.TemporaryDirectory() as d:
            try:
                subprocess.run(['pdftoppm', '-png', '-l', str(n), '-scale-to', '1100' if self.com_midia else '420', c, d + '/p'],
                               timeout=12, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                return False
            pgs = [QPixmap(str(p)) for p in sorted(Path(d).glob('*.png'))]
        for p in pgs:
            r = QLabel(alignment=Qt.AlignCenter)
            r.setPixmap(p)
            cx.addWidget(r)
        cx.addStretch()
        velho = self.paginas.takeWidget()     # apagar o antigo na hora derruba o app se a troca vem de um
        self.paginas.setWidget(w)              # evento dele; sai da tela e é apagado pelo laço de eventos
        if velho is not None:
            velho.hide()
            velho.setParent(self.paginas)
            velho.deleteLater()
        return bool(pgs)

    def _montar_pacote(self):
        """Visualização Rápida de um zip/tar/7z: ícone, nome e resumo no alto e a lista do que há dentro."""
        self.pacote = QWidget()
        cx = QVBoxLayout(self.pacote)
        cx.setContentsMargins(12, 10, 12, 0)
        topo = QHBoxLayout()
        topo.setSpacing(14)
        self.pacote_icone = QLabel()
        self.pacote_nome = QLabel(textFormat=Qt.RichText, wordWrap=True)
        topo.addWidget(self.pacote_icone)
        topo.addWidget(self.pacote_nome, 1)
        cx.addLayout(topo)
        self.pacote_lista = QTreeWidget(rootIsDecorated=True, alternatingRowColors=True, uniformRowHeights=True,
                                        focusPolicy=Qt.NoFocus, selectionMode=QAbstractItemView.NoSelection)
        self.pacote_lista.setHeaderLabels(['Nome', 'Tamanho'])
        self.pacote_lista.setFrameShape(QTreeWidget.NoFrame)
        self.pacote_lista.header().setStretchLastSection(False)
        self.pacote_lista.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.pacote_lista.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        cx.addWidget(self.pacote_lista, 1)
        self.addWidget(self.pacote)

    def _pacote(self, c):
        try:
            r = listar_pacote(c)
        except (ErroPacote, OSError, zipfile.BadZipFile, tarfile.TarError, EOFError, zlib.error, lzma.LZMAError,
                ValueError, subprocess.SubprocessError):
            return False   # danificado, ou 7z sem o 7-Zip: fica o ícone com os detalhes
        prov = QApplication.instance().provedor
        self.pacote_icone.setPixmap(prov.icon(QFileInfo(c)).pixmap(64))
        tam = lambda b: LOCAL.formattedDataSize(b, 1, QLocale.DataSizeSIFormat)
        n = r['total']
        linha = f'{n} {"item" if n == 1 else "itens"}' + (f' · {tam(r["bytes"])} expandido' if r['bytes'] else '')
        if r['senha']:
            linha += ' · protegido por senha'
        if r['mais']:
            linha += f' · mostrando os primeiros {len(r["itens"])}'
        self.pacote_nome.setText(f'<b style="font-size:large">{html.escape(os.path.basename(c))}</b><br>'
                                 f'<span>{html.escape(linha)}</span>')
        L = self.pacote_lista
        L.clear()
        pastas = {}
        ic_pasta = QIcon.fromTheme('folder')

        def pasta_de(caminho):
            if not caminho:
                return L.invisibleRootItem()
            if caminho not in pastas:
                pai, _, nome = caminho.rpartition('/')
                it = QTreeWidgetItem(pasta_de(pai), [nome, '—'])
                it.setIcon(0, ic_pasta)
                it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                pastas[caminho] = it
            return pastas[caminho]
        for caminho, b, eh_pasta in sorted(r['itens'], key=lambda x: x[0].casefold()):
            if eh_pasta:
                pasta_de(caminho)
                continue
            pai, _, nome = caminho.rpartition('/')
            it = QTreeWidgetItem(pasta_de(pai), [nome, tam(b)])
            it.setIcon(0, QIcon.fromTheme(MIMES.mimeTypeForFile(nome, QMimeDatabase.MatchExtension).iconName(),
                                          QIcon.fromTheme('text-x-generic')))
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        if L.topLevelItemCount() <= 3:   # um só nível no topo (a pasta do projeto): já aberto, como no Mac
            for k in range(L.topLevelItemCount()):
                L.topLevelItem(k).setExpanded(True)
        return True

    def _detalhes(self, info):
        prov = QApplication.instance().provedor
        self.ficha.setPixmap(prov.icon(info).pixmap(192))
        self.setCurrentWidget(self.ficha)

    def _ajustar(self):
        if self.pix:
            t = self.size()
            p = self.pix if self.pix.width() <= t.width() and self.pix.height() <= t.height() \
                else self.pix.scaled(t, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.imagem.setPixmap(p)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajustar()


def resumo(c):
    i = QFileInfo(c)
    if i.isDir():
        try:
            n = len([x for x in os.listdir(c) if not x.startswith('.')])
        except OSError:
            n = 0
        linha = '1 item' if n == 1 else f'{n} itens'
    else:
        linha = f'{tipo(c).comment()} · {LOCAL.formattedDataSize(i.size(), 1, QLocale.DataSizeSIFormat)}'
    return linha, 'Modificado em ' + LOCAL.toString(i.lastModified(), QLocale.ShortFormat)


class Detalhe(QWidget):
    """Última coluna, com a prévia pequena e os dados do arquivo."""

    def __init__(self):
        super().__init__()
        self.conteudo = Conteudo(False)
        self.dados = QLabel(wordWrap=True, textFormat=Qt.RichText)
        cx = QVBoxLayout(self)
        cx.addWidget(self.conteudo, 1)
        cx.addWidget(self.dados)
        self.setMinimumWidth(200)

    def mostrar(self, c):
        self.conteudo.mostrar(c)
        a, b = resumo(c)
        self.dados.setText(f'<b>{html.escape(os.path.basename(c))}</b><br><small>{html.escape(a)}<br>{html.escape(b)}</small>')


class Olhada(QWidget):
    """Prévia grande, aberta com a barra de espaço."""

    def __init__(self, dona):
        super().__init__(dona, Qt.Tool)
        self.dona = dona
        self.conteudo = Conteudo(True)
        cx = QVBoxLayout(self)
        cx.setContentsMargins(8, 8, 8, 8)
        cx.addWidget(self.conteudo)
        self.resize(860, 600)

    def mostrar(self, c):
        self.setWindowTitle(os.path.basename(c))
        if not self.isVisible():
            g = self.dona.frameGeometry() if self.dona else QApplication.primaryScreen().availableGeometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
            self.show()
        self.conteudo.mostrar(c)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Escape):
            self.close()
        elif e.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right) and self.dona:
            QApplication.sendEvent(self.dona.visao(), e)  # segue navegando com a prévia aberta
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.dona:
            self.close()
            self.dona.abrir()

    def paintEvent(self, _):
        # O tema deixa a janela translúcida; aqui o fundo precisa ser opaco
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), self.palette().base().color())

    def closeEvent(self, e):
        self.conteudo.parar()
        e.accept()


# ---------------------------------------------------------------- busca

class Busca(QThread):
    achou = pyqtSignal(list)

    def __init__(self, raiz, termo, ocultos):
        super().__init__()
        self.raiz, self.termo, self.ocultos = raiz, termo.casefold(), ocultos

    def run(self):
        total, lote = 0, []
        for d, subs, arqs in os.walk(self.raiz):
            if self.isInterruptionRequested():
                return
            if not self.ocultos:
                subs[:] = [s for s in subs if not s.startswith('.')]
                arqs = [a for a in arqs if not a.startswith('.')]
            lote += [os.path.join(d, n) for n in subs + arqs if self.termo in n.casefold()]
            if len(lote) >= 40:
                self.achou.emit(lote)
                total, lote = total + len(lote), []
            if total > 1000:
                break
        self.achou.emit(lote)


# ---------------------------------------------------------------- Lixeira dentro do app

class Lixeira(QWidget):
    """Como a Lixeira do Finder: lista, Colocar de Volta, Apagar Imediatamente e Esvaziar."""
    mudou = pyqtSignal()

    def __init__(self, dona):
        super().__init__()
        self.dona = dona
        self.lista = QListWidget()
        self.lista.setIconSize(QSize(24, 24))
        self.lista.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu)
        self.lista.itemDoubleClicked.connect(lambda it: kio('exec', it.data(Qt.UserRole)[0]))
        self.lista.itemSelectionChanged.connect(self.mudou)
        topo = QHBoxLayout()
        topo.setContentsMargins(10, 6, 10, 6)
        self.aviso = QLabel('Lixeira')
        self.esvaziar_b = QPushButton('Esvaziar')
        self.esvaziar_b.clicked.connect(self.esvaziar)
        topo.addWidget(self.aviso, 1)
        topo.addWidget(self.esvaziar_b)
        cx = QVBoxLayout(self)
        cx.setContentsMargins(0, 0, 0, 0)
        cx.setSpacing(0)
        cx.addLayout(topo)
        cx.addWidget(self.lista, 1)
        self.vigia = QTimer(self, interval=2000, timeout=self.atualizar)

    def showEvent(self, e):
        self.atualizar()
        self.vigia.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.vigia.stop()
        super().hideEvent(e)

    def atualizar(self):
        itens = itens_lixeira()
        chaves = [x[0] for x in itens]
        if chaves == [self.lista.item(n).data(Qt.UserRole)[0] for n in range(self.lista.count())]:
            return
        marcados = {i.data(Qt.UserRole)[0] for i in self.lista.selectedItems()}
        self.lista.clear()
        prov = QApplication.instance().provedor
        for x in itens:
            i = QListWidgetItem(prov.icon(QFileInfo(x[0])), f'{os.path.basename(x[2])}   —   {os.path.dirname(x[2])}')
            i.setData(Qt.UserRole, x)
            i.setToolTip(f'Original: {x[2]}\nApagado em: {x[3].replace("T", " ")}')
            self.lista.addItem(i)
            i.setSelected(x[0] in marcados)
        self.esvaziar_b.setEnabled(bool(itens))
        self.mudou.emit()

    def selecionados(self):
        return [i.data(Qt.UserRole) for i in self.lista.selectedItems()]

    def por_de_volta(self, itens=None):
        erros = []
        for arq, info, orig, _ in itens or self.selecionados():
            e = restaurar(arq, info, orig)
            if e:
                erros.append(e)
        self.atualizar()
        if erros:
            QMessageBox.warning(self, 'Colocar de Volta', '\n'.join(erros[:5]))

    def _confirmar(self, texto):
        return self.dona.confirmar(texto)

    def apagar(self):
        s = self.selecionados()
        if s and self._confirmar(f'Tem certeza de que deseja apagar {"este item" if len(s) == 1 else f"estes {len(s)} itens"} '
                                 'imediatamente? Não será possível desfazer esta ação.'):
            for arq, info, _, _ in s:
                apagar_da_lixeira(arq, info)
            self.atualizar()

    def esvaziar(self):
        itens = itens_lixeira()
        if itens and self._confirmar('Tem certeza de que deseja apagar permanentemente os itens da Lixeira? '
                                     'Não será possível desfazer esta ação.'):
            for arq, info, _, _ in itens:
                apagar_da_lixeira(arq, info)
            if som is not None:
                som.tocar('trash-empty')        # o som de Esvaziar Lixeira
            self.atualizar()

    def copiar(self):
        copiar_para_area([x[0] for x in self.selecionados()])

    def montar_menu(self, p):
        """Num item: Colocar de Volta…; no vazio: Esvaziar Lixeira (como no Finder)."""
        it = self.lista.itemAt(p)
        if it is None:
            self.lista.clearSelection()
        elif not it.isSelected():
            self.lista.clearSelection()
            it.setSelected(True)
            self.lista.setCurrentItem(it)
        m = macmenu.Menu('', self)
        if it is None:
            m.item('Esvaziar Lixeira', self.esvaziar, ativo=self.lista.count() > 0)
            return m
        n = len(self.selecionados())
        m.item('Colocar de Volta', self.por_de_volta)
        m.item('Apagar Imediatamente…', self.apagar)
        m.separador()
        m.item('Obter Informações', lambda: [kio('openProperties', x[0]) for x in self.selecionados()[:5]])
        m.item('Copiar' if n == 1 else f'Copiar {n} Itens', self.copiar)
        return m

    def _menu(self, p):
        self.montar_menu(p).mostrar(self.lista.viewport().mapToGlobal(p))


# ---------------------------------------------------------------- janela

class Folgado(QStyledItemDelegate):
    """Linhas mais altas, como no Finder, e as bolinhas das etiquetas coloridas."""

    def sizeHint(self, op, i):
        t = super().sizeHint(op, i)
        v = op.widget
        if isinstance(v, QListView) and v.viewMode() == QListView.IconMode:
            # Nos ícones, toda célula ocupa a grade inteira: com uniformItemSizes o Qt copia o tamanho
            # do primeiro item, e um primeiro item mais baixo (miniatura larga) cortava os nomes dos outros.
            g = v.gridSize()
            return QSize(g.width() - 8, g.height() - 4)
        t.setHeight(max(t.height(), 26))
        return t

    def paint(self, p, op, i):
        super().paint(p, op, i)
        if i.column() != 0 or not hasattr(i.model(), 'filePath'):
            return
        cores = [macmenu.COR_ETIQUETA[t] for t in etiquetas_de(i.model().filePath(i)) if t in macmenu.COR_ETIQUETA]
        if not cores:
            return
        lado, r = 9, op.rect
        icones = op.decorationPosition == op.Top
        # nos ícones, no canto do ícone; nas listas, no fim do nome (até 3 sobrepostas)
        largura = lado + 5 * (min(len(cores), 3) - 1)
        if icones:
            x = r.center().x() + 22
        else:  # logo depois do nome, como no Finder
            nome = op.fontMetrics.horizontalAdvance(str(i.data(Qt.DisplayRole)))
            x = min(r.left() + op.decorationSize.width() + 20 + nome, r.right() - 6 - largura)
        y = r.top() + 6 if icones else r.center().y() - lado // 2
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        for n, cor in enumerate(cores[:3]):
            p.setPen(QPen(op.palette.base().color(), 1.2))
            p.setBrush(QColor(cor))
            p.drawEllipse(x + 5 * n, y, lado, lado)
        p.restore()


class DelegadoLateral(QStyledItemDelegate):
    """Itens da barra lateral; discos e servidores ganham o botão ⏏ à direita, como no Finder."""
    EJETAVEL = Qt.UserRole + 1

    @staticmethod
    def area_ejetar(r):
        return r.adjusted(r.width() - 26, 0, -6, 0)

    def paint(self, p, op, i):
        super().paint(p, op, i)
        if i.data(self.EJETAVEL):
            r = self.area_ejetar(op.rect)
            cor = op.palette.color(op.palette.HighlightedText if op.state & 0x8000 else op.palette.Text)
            cor.setAlpha(170)
            lado = 14
            pm = SERV.simbolo('ejetar', cor, lado) if SERV else None
            if pm:
                p.drawPixmap(r.center().x() - lado // 2, r.center().y() - lado // 2, pm)


class Janela(QMainWindow):
    abertas = []

    def __init__(self, raiz=CASA, selecionar=None):
        super().__init__()
        Janela.abertas.append(self)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowIcon(QIcon.fromTheme('system-file-manager'))
        self.cfg = QSettings('macbook', 'arquivos')
        self.modelo = Modelo(self)
        # o modelo lê as pastas em segundo plano: o rodapé ("5 itens") se atualiza quando a pasta atual termina de carregar
        self.modelo.directoryLoaded.connect(lambda c: c == self.aqui() and self._rodape())
        self.passado, self.futuro, self.raiz, self.busca = [], [], None, None
        self.historia = []  # pilha do Desfazer (Cmd+Z)
        self.modelo.renomeado.connect(self._renomeou)
        self.modelo.recusado.connect(lambda t: QMessageBox.warning(self, 'Renomear', t))
        self.modelo.copiado.connect(lambda novos: self._lembrar(('copiar', novos)))
        self.modelo.movido.connect(lambda pares: self._lembrar(('mover', pares)))
        self.modelo.rowsRemoved.connect(lambda *_: QTimer.singleShot(0, self._reparar))
        self.ctx = ContextoJanela(self)
        self._visoes()
        self._lateral()
        self._acoes()
        self._montar()
        self.olhada = Olhada(self)
        QApplication.instance().installEventFilter(self)  # alcança também as colunas internas
        self.resize(self.cfg.value('tamanho', QSize(1000, 600)))
        self.modo(int(self.cfg.value('modo', COLUNAS)))
        self.ir(raiz if raiz == LIXO or os.path.isdir(raiz) else CASA)
        if selecionar:
            QTimer.singleShot(400, lambda: self.marcar(selecionar))

    # ---- construção
    def _visoes(self):
        self.icones = QListView(viewMode=QListView.IconMode, resizeMode=QListView.Adjust, movement=QListView.Static,
                                wordWrap=True, uniformItemSizes=True, spacing=6)
        self.icones.setIconSize(QSize(72, 72))
        self.icones.setGridSize(QSize(124, 124))
        self.icones.setItemDelegate(Folgado(self))
        self.lista = QTreeView(sortingEnabled=True, uniformRowHeights=True, alternatingRowColors=True)
        self.colunas = QColumnView()
        self.colunas.setIconSize(QSize(18, 18))
        self.colunas.setColumnWidths([230] * 30)
        self.colunas.setItemDelegate(Folgado(self))
        self.lista.setItemDelegate(Folgado(self))
        self.pilha = QStackedWidget()
        for v in (self.icones, self.lista, self.colunas):
            v.setModel(self.modelo)
            v.setSelectionMode(QAbstractItemView.ExtendedSelection)
            v.setEditTriggers(QAbstractItemView.NoEditTriggers)
            v.setDragEnabled(True)
            v.setAcceptDrops(True)
            v.setDragDropMode(QAbstractItemView.DragDrop)
            v.setDefaultDropAction(Qt.MoveAction)
            v.setContextMenuPolicy(Qt.CustomContextMenu)
            v.customContextMenuRequested.connect(self.menu_contexto)
            self.pilha.addWidget(v)
        self.icones.doubleClicked.connect(lambda i: self.abrir())
        self.lista.doubleClicked.connect(lambda i: self.abrir())
        self.colunas.doubleClicked.connect(lambda i: self.modelo.isDir(i) or self.abrir())
        self.lista.sortByColumn(0, Qt.AscendingOrder)
        self.lista.setColumnWidth(0, 340)
        self.ordenar(int(self.cfg.value('ordem_coluna', 0)), int(self.cfg.value('ordem_sentido', 0)), salvar=False)
        lado = int(self.cfg.value('tamanho_icones', 72))
        if lado != 72:
            self.tamanho_icones(lado, salvar=False)
        self.detalhe = Detalhe()
        self.colunas.setPreviewWidget(self.detalhe)
        self.colunas.updatePreviewWidget.connect(lambda i: self.detalhe.mostrar(self.modelo.filePath(i)))
        for v in (self.icones, self.lista, self.colunas):
            v.selectionModel().currentChanged.connect(self._mudou)
            v.selectionModel().selectionChanged.connect(lambda *_: self._rodape())
        self.achados = QListWidget()
        self.achados.setIconSize(QSize(24, 24))
        self.achados.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.achados.itemDoubleClicked.connect(lambda _: self.abrir())
        self.achados.currentItemChanged.connect(lambda *_: self._mudou())
        self.achados.setContextMenuPolicy(Qt.CustomContextMenu)
        self.achados.customContextMenuRequested.connect(self.menu_contexto)
        self.pilha.addWidget(self.achados)
        self.lixo = Lixeira(self)
        self.lixo.mudou.connect(self._rodape)
        self.pilha.addWidget(self.lixo)

    def _lateral(self):
        self.lateral = QListWidget()
        try:                             # Aparência ▸ Tamanho dos ícones na barra lateral (arquivos/estilo)
            from pomar_estilo import tamanho_barra_lateral
            lado = tamanho_barra_lateral()
        except ImportError:
            lado = 18
        self.lateral.setIconSize(QSize(lado, lado))
        self.lateral.setMinimumWidth(150)
        self.lateral.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lateral.setTextElideMode(Qt.ElideRight)
        self.lateral.setFocusPolicy(Qt.NoFocus)
        self.lateral.itemClicked.connect(self._foi_lateral)
        self.lateral.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lateral.customContextMenuRequested.connect(self._menu_lateral)
        self.lateral.setItemDelegate(DelegadoLateral(self.lateral))
        self.discos, self.remotos, self.servidores, self._estado_lateral = None, [], [], None
        self.descoberta = SERV.Descoberta.instancia() if SERV else None
        if self.descoberta:
            self.descoberta.mudou.connect(self._preencher_lateral)
            self.descoberta.pedir()
        self.conexoes = []
        self._preencher_lateral()
        self.relogio = QTimer(self, interval=1500, timeout=self._vigiar)
        self.relogio.start()

    def _vigiar(self):
        if self.descoberta and self.isVisible():
            self.descoberta.pedir()      # no máximo uma busca por minuto, em segundo plano
        self._preencher_lateral()
        if self.raiz and not self.na_lixeira() and not os.path.isdir(self.raiz):
            self._reparar()  # a pasta aberta sumiu por fora (outro programa, disco ejetado)

    def _preencher_lateral(self):
        discos = [(v.name() or os.path.basename(v.rootPath()) or 'Disco', v.rootPath()) for v in QStorageInfo.mountedVolumes()
                  if v.isValid() and v.rootPath().startswith(('/media/', '/run/media/', '/mnt/'))]
        remotos = SERV.montagens() if SERV else []
        servidores = list(self.descoberta.servidores) if self.descoberta else []
        if (discos, remotos, servidores) == self._estado_lateral:
            return
        self._estado_lateral = (discos, remotos, servidores)
        self.discos, self.remotos, self.servidores = discos, remotos, servidores
        self.lateral.clear()

        def titulo(t):
            i = QListWidgetItem(t)
            i.setFlags(Qt.NoItemFlags)
            f = i.font()
            f.setPointSizeF(f.pointSizeF() * .85)
            f.setBold(True)
            i.setFont(f)
            self.lateral.addItem(i)

        def item(t, c, ic, ejetavel=False, reserva=None):
            icone = QIcon.fromTheme(ic)
            if icone.isNull() and reserva and SERV:
                icone = QIcon(SERV.simbolo(reserva, self.palette().text().color(), 18))
            i = QListWidgetItem(icone, t)
            i.setData(Qt.UserRole, c)
            i.setData(DelegadoLateral.EJETAVEL, ejetavel)
            self.lateral.addItem(i)
            return i

        titulo('Favoritos')
        vistos = set(self.removidos_lateral())
        for t, c, ic in ESPECIAIS:
            if os.path.isdir(c) and c not in vistos:
                vistos.add(c)
                item(t, c, ic)
        titulo('Locais')
        item('Computador', '/', 'drive-harddisk')
        for t, c in discos:
            item(t, c, 'drive-removable-media', True)
        for t, c in remotos:
            item(t, c, 'folder-remote', True, 'servidor')
        item('Lixeira', 'trash:/', 'user-trash')
        if SERV:
            titulo('Rede')
            for s in servidores:
                item(s['nome'], 'servidor:' + s['urls'][0], 'network-server', reserva='servidor').setToolTip(
                    '\n'.join(s['urls']))
            item('Conectar ao Servidor…', 'servidor:', 'network-connect', reserva='globo')
        self._marcar_lateral()

    def _marcar_lateral(self):
        self.lateral.clearSelection()
        for n in range(self.lateral.count()):
            i = self.lateral.item(n)
            if i.data(Qt.UserRole) and i.data(Qt.UserRole) == self.raiz:
                self.lateral.setCurrentItem(i)

    def _foi_lateral(self, i):
        c = i.data(Qt.UserRole)
        if c and c.startswith('servidor:'):
            self._marcar_lateral()
            self.conectar(c[len('servidor:'):] or None)
        elif c:
            self.ir(c)

    def removidos_lateral(self):
        v = self.cfg.value('lateral_removidos', [])
        return [v] if isinstance(v, str) else list(v or [])

    def remover_lateral(self, c):
        self.cfg.setValue('lateral_removidos', sorted(set(self.removidos_lateral()) | {c}))
        for j in Janela.abertas:
            j._estado_lateral = None
            j._preencher_lateral()

    def restaurar_lateral(self):
        self.cfg.remove('lateral_removidos')
        for j in Janela.abertas:
            j._estado_lateral = None
            j._preencher_lateral()

    def mostrar_em_recipiente(self, c):
        self.ir(os.path.dirname(c.rstrip('/')) or '/')
        self.quando_existir([c], lambda: self.marcar(c))

    def montar_menu_lateral(self, p):
        """Favorito, disco/servidor montado, Lixeira ou item da Rede, como na barra lateral do Finder."""
        i = self.lateral.itemAt(p)
        c = i and i.data(Qt.UserRole)
        if not c:
            return None
        m = macmenu.Menu('', self)
        remotos = [d for _, d in self.remotos]
        if c.startswith('servidor:'):
            url = c[len('servidor:'):]
            if url:
                m.item('Conectar', lambda: self.conectar(url))
                m.item('Conectar Como…', lambda: self.conectar(url, dialogo=True))
                m.separador()
                m.item('Copiar Endereço', lambda: QApplication.clipboard().setText(url))
            else:
                m.item('Conectar ao Servidor…', self.conectar)
        elif c == LIXO:
            m.item('Abrir em Nova Aba', lambda: Janela(LIXO).show())
            m.separador()
            m.item('Esvaziar Lixeira', self.lixo.esvaziar, ativo=bool(itens_lixeira()))
        elif c == '/' or c in [d for _, d in self.discos] or c in remotos:
            m.item('Abrir em Nova Aba', lambda: Janela(c).show())
            m.separador()
            m.item('Obter Informações', lambda: kio('openProperties', c))
            if c != '/':
                m.separador()
                m.item(f'Ejetar “{i.text()}”', lambda: self.ejetar(c))
            url = c in remotos and self._url_mapeada(c)
            if c in remotos:
                m.separador()
                m.item('Reconectar ao Iniciar a Sessão', (lambda: SERV.Config().mapear(url, False)) if url else None,
                       ativo=bool(url), marcado=bool(url),
                       dica='Para mapear, conecte com ⌘K e marque “Reconectar ao iniciar a sessão”.')
        else:
            m.item('Abrir em Nova Aba', lambda: Janela(c).show())
            m.separador()
            m.item('Mostrar na Pasta Recipiente', lambda: self.mostrar_em_recipiente(c))
            m.item('Obter Informações', lambda: kio('openProperties', c))
            m.separador()
            m.item('Remover da Barra Lateral', lambda: self.remover_lateral(c))
            m.separador()
            macmenu.menu_compartilhar(m, [c], compartilhar_por_perto, compartilhar)
        return m

    def _menu_lateral(self, p):
        m = self.montar_menu_lateral(p)
        if m:
            m.mostrar(self.lateral.viewport().mapToGlobal(p))

    def _acoes(self):
        def a(texto, fn, *teclas, icone=None, marca=False):
            x = QAction(texto, self, checkable=marca)
            x.setShortcuts([QKeySequence(t) for t in teclas])
            if icone:
                x.setIcon(QIcon.fromTheme(icone))
            x.triggered.connect(lambda *_: fn())
            self.addAction(x)
            return x
        b = self.menuBar()
        m = b.addMenu('Arquivo')
        self.a_nova = a('Nova Janela', lambda: Janela(self.aqui()).show(), 'Ctrl+N')
        self.a_pasta = a('Nova Pasta', self.nova_pasta, 'Ctrl+Shift+N')
        self.a_abrir = a('Abrir', self.abrir, 'Ctrl+O', 'Ctrl+Down')
        self.a_olhar = a('Visualização Rápida', self.olhar, 'Ctrl+Y')
        self.a_info = a('Obter Informações', self.informacoes, 'Ctrl+I')
        self.a_nome = a('Renomear', self.renomear, 'F2')
        self.a_dup = a('Duplicar', self.duplicar, 'Ctrl+D')
        self.a_zip = a('Comprimir', self.comprimir)
        self.a_lixo = a('Mover para a Lixeira', self.lixeira, 'Ctrl+Backspace', 'Delete')
        self.a_esvaziar = a('Esvaziar Lixeira…', lambda: self.lixo.esvaziar(), 'Ctrl+Shift+Backspace')
        self.a_ejetar = a('Ejetar', lambda: self.ejetar(self.aqui()), 'Ctrl+E')
        self.a_dolphin = a('Abrir pasta no Dolphin', lambda: executar('dolphin', self.aqui()))
        self.a_terminal = a('Abrir Terminal aqui', lambda: terminal(self.aqui()))
        fechar = a('Fechar Janela', self.close, 'Ctrl+W')
        for x in (self.a_nova, self.a_pasta, None, self.a_abrir, self.a_olhar, self.a_info, None, self.a_nome,
                  self.a_dup, self.a_zip, None, self.a_lixo, self.a_esvaziar, self.a_ejetar, None,
                  self.a_terminal, self.a_dolphin, None, fechar):
            m.addAction(x) if x else m.addSeparator()
        m = b.addMenu('Editar')
        self.a_desfazer = a('Desfazer', self.desfazer, 'Ctrl+Z')
        m.addAction(self.a_desfazer)
        m.addSeparator()
        self.a_mover = a('Mover Item Para Cá', lambda: self.colar(mover=True), 'Ctrl+Alt+V')
        self.a_recortar = a('Recortar', lambda: self.copiar(True), 'Ctrl+X', 'Shift+Delete')
        self.a_copiar = a('Copiar', self.copiar, 'Ctrl+C', 'Ctrl+Insert')
        self.a_colar = a('Colar', self.colar, 'Ctrl+V', 'Shift+Insert')
        self.a_caminho = a('Copiar como caminho', lambda: QApplication.clipboard().setText('\n'.join(self.selecao() or [self.aqui()])), 'Ctrl+Alt+C')
        for x in (self.a_recortar, self.a_copiar, self.a_colar, self.a_mover, self.a_caminho,
                  a('Selecionar tudo', lambda: self.visao().selectAll(), 'Ctrl+A'),
                  a('Buscar', lambda: (self.campo.setFocus(Qt.ShortcutFocusReason), self.campo.selectAll()), 'Ctrl+F')):
            m.addAction(x)
        m = b.addMenu('Visualizar')
        g = QActionGroup(self)
        self.a_modos = []
        for n, (t, ic) in enumerate([('como Ícones', 'view-list-icons'), ('como Lista', 'view-list-details'), ('como Colunas', 'view-file-columns')]):
            x = a(t, lambda n=n: self.modo(n), f'Ctrl+{n + 1}', icone=ic, marca=True)
            g.addAction(x)
            m.addAction(x)
            self.a_modos.append(x)
        m.addSeparator()
        self.a_ocultos = a('Mostrar Arquivos Ocultos', self.ocultos, 'Ctrl+Shift+.', 'Ctrl+Shift+>', 'Ctrl+H', marca=True)
        m.addAction(self.a_ocultos)
        m.addSeparator()
        m.addAction(a('Mostrar Opções de Visualização', self.opcoes_visualizacao, 'Ctrl+J'))
        m.addAction(a('Restaurar Favoritos da Barra Lateral', self.restaurar_lateral))
        m = b.addMenu('Ir')
        self.a_volta = a('Voltar', self.voltar, 'Ctrl+[', 'Alt+Left', icone='go-previous')
        self.a_avanca = a('Avançar', self.avancar, 'Ctrl+]', 'Alt+Right', icone='go-next')
        for x in (self.a_volta, self.a_avanca, a('Pasta Superior', self.subir, 'Ctrl+Up', 'Ctrl+Home')):
            m.addAction(x)
        m.addSeparator()
        teclas = {'Início': 'Ctrl+Shift+H', 'Mesa': 'Ctrl+Shift+D', 'Documentos': 'Ctrl+Shift+O', 'Downloads': 'Ctrl+Alt+L'}
        for t, c, ic in ESPECIAIS:
            x = a(t, lambda c=c: self.ir(c), *([teclas[t]] if t in teclas else []), icone=ic)
            m.addAction(x)
        m.addAction(a('Computador', lambda: self.ir('/'), 'Ctrl+Shift+C', icone='drive-harddisk'))
        m.addAction(a('Lixeira', lambda: self.ir(LIXO), icone='user-trash'))
        m.addSeparator()
        m.addAction(a('Ir para a Pasta…', self.ir_para, 'Ctrl+Shift+G'))
        self.a_conectar = a('Conectar ao Servidor…', self.conectar, 'Ctrl+K')
        self.a_conectar.setEnabled(SERV is not None)
        m.addAction(self.a_conectar)

    def _montar(self):
        t = QToolBar(movable=False, iconSize=QSize(18, 18))
        t.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(t)
        t.addAction(self.a_volta)
        t.addAction(self.a_avanca)
        self.titulo = QLabel()
        f = self.titulo.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.15)
        self.titulo.setFont(f)
        self.titulo.setContentsMargins(10, 0, 10, 0)
        self.titulo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        t.addWidget(self.titulo)
        for x in self.a_modos:
            t.addAction(x)
        self.campo = QLineEdit(placeholderText='Buscar', clearButtonEnabled=True)
        self.campo.setFixedWidth(190)
        self.espera = QTimer(self, singleShot=True, interval=350, timeout=self.buscar)
        self.campo.textChanged.connect(lambda _: self.espera.start())
        esp = QWidget()
        esp.setFixedWidth(10)
        t.addWidget(esp)
        t.addWidget(self.campo)
        d = QSplitter()
        d.addWidget(self.lateral)
        d.addWidget(self.pilha)
        d.setSizes([180, 820])
        d.setStretchFactor(1, 1)
        d.setCollapsible(0, False)
        self.setCentralWidget(d)
        self.rodape = QLabel(alignment=Qt.AlignCenter)
        self.statusBar().addWidget(self.rodape, 1)
        self.tarefas = Progresso()   # comprimir/expandir demorados: título, barra e parar, no canto do rodapé
        self.statusBar().addPermanentWidget(self.tarefas)

    # ---- estado
    def visao(self):
        return self.pilha.currentWidget()

    def na_lixeira(self):
        return self.raiz == LIXO

    def selecao(self):
        v = self.visao()
        if v is self.achados:
            return [i.data(Qt.UserRole) for i in v.selectedItems()]
        if v is self.lixo:
            return []
        return [self.modelo.filePath(i) for i in v.selectionModel().selectedIndexes() if i.column() == 0]

    def coluna_ativa(self):
        """Nas colunas, a lista interna com o foco (ou a da seleção)."""
        f = QApplication.focusWidget()
        if isinstance(f, QAbstractItemView) and f is not self.colunas and self.colunas.isAncestorOf(f):
            return f
        return None

    def aqui(self):
        """Pasta em que o usuário está. Nas colunas, a da coluna ativa, como no Finder."""
        if self.na_lixeira():
            return LIXO
        if self.visao() is self.colunas:
            col = self.coluna_ativa()
            if col is not None and col.rootIndex().isValid():
                c = self.modelo.filePath(col.rootIndex())
                if os.path.isdir(c):
                    return c
            s = self.selecao()
            if s and os.path.isdir(os.path.dirname(s[0])):
                return os.path.dirname(s[0])
        return self.raiz

    def _mudou(self, *_):
        s = self.visao()
        if self.olhada.isVisible():
            c = (s.currentItem().data(Qt.UserRole) if s.currentItem() else None) if s is self.achados else self.modelo.filePath(s.currentIndex())
            if c:
                self.olhada.mostrar(c)
        self._rodape()

    def _rodape(self):
        if self.na_lixeira():
            self.setWindowTitle('Lixeira')
            self.titulo.setText('Lixeira')
            n, s = self.lixo.lista.count(), len(self.lixo.selecionados())
            self.rodape.setText((f'{s} de {n} selecionado{"s" if s > 1 else ""}' if s else f'{n} {"item" if n == 1 else "itens"}'))
            return
        aqui = self.aqui()
        rede = SERV and SERV.montagem_de(aqui)
        nome = SERV.nome_montagem(aqui)[0] if rede == aqui else os.path.basename(aqui)  # “Dados em nas”, não o nome do GVFS
        self.setWindowTitle(nome or 'Computador')
        self.titulo.setText(self.windowTitle())
        n = len(self.selecao())
        total = self.modelo.rowCount(self.modelo.index(aqui))
        bytes_livres = QStorageInfo(aqui).bytesAvailable()
        livre = LOCAL.formattedDataSize(bytes_livres, 1, QLocale.DataSizeSIFormat)
        itens = f'{n} de {total} selecionado{"s" if n > 1 else ""}' if n else f'{total} {"item" if total == 1 else "itens"}'
        # Servidores que não informam o espaço livre (WebDAV, FTP) mostram só os itens
        self.rodape.setText(itens if rede and bytes_livres <= 0 else f'{itens}, {livre} disponíveis')

    # ---- navegação
    def ir(self, c, historico=True):
        if c != LIXO and not os.path.isdir(c):
            return
        if historico and self.raiz and self.raiz != c:
            self.passado.append(self.raiz)
            self.futuro.clear()
        self.raiz = c
        if self.campo.text():
            self.campo.blockSignals(True)
            self.campo.clear()
            self.campo.blockSignals(False)
        self._parar_busca()
        lixo = c == LIXO
        for x in self.a_modos:
            x.setEnabled(not lixo)
        self.campo.setEnabled(not lixo)
        if lixo:
            self.pilha.setCurrentWidget(self.lixo)
        else:
            if self.visao() in (self.achados, self.lixo):
                self.pilha.setCurrentIndex(self.modo_atual)
            i = self.modelo.index(c)
            for v in (self.icones, self.lista, self.colunas):
                v.selectionModel().clear()
                v.setRootIndex(i)
        self.a_volta.setEnabled(bool(self.passado))
        self.a_avanca.setEnabled(bool(self.futuro))
        self._marcar_lateral()
        self._rodape()
        self._focar_lista()
        QTimer.singleShot(0, self._focar_lista)  # as colunas criam a lista da pasta depois

    def _focar_lista(self):
        """Como no Finder: ao abrir a janela ou trocar de pasta, o teclado vale na lista (⌘A, Enter, setas).
        Nas colunas, o foco vai para a coluna da pasta aberta, não para a moldura do QColumnView."""
        v = self.visao()
        if v is self.colunas:
            cols = [c for c in v.findChildren(QAbstractItemView) if c is not v and c.isVisible()]
            raiz = self.modelo.index(self.aqui())
            alvo = next((c for c in cols if c.rootIndex() == raiz), None) or (cols[-1] if cols else None)
            if alvo is not None:
                return alvo.setFocus(Qt.OtherFocusReason)
        v.setFocus(Qt.OtherFocusReason)

    def voltar(self):
        if self.passado:
            self.futuro.append(self.raiz)
            self.ir(self.passado.pop(), False)

    def avancar(self):
        if self.futuro:
            self.passado.append(self.raiz)
            self.ir(self.futuro.pop(), False)

    def subir(self):
        if self.na_lixeira():
            return
        antes = self.raiz
        self.ir(os.path.dirname(self.raiz))
        self.marcar(antes)

    def ir_para(self, c=None):
        if c is None:
            c, ok = QInputDialog.getText(self, 'Ir para a Pasta', 'Ir para a pasta:', text=self.aqui() if not self.na_lixeira() else CASA)
            if not ok:
                return
        c = os.path.expanduser(c.strip())
        if os.path.isfile(c):
            self.ir(os.path.dirname(c))
            self.marcar(c)
        elif os.path.isdir(c):
            self.ir(c)
        else:
            QMessageBox.warning(self, 'Ir para a Pasta', f'A pasta “{c}” não foi encontrada.')

    def marcar(self, c):
        i = self.modelo.index(c)
        if i.isValid():
            v = self.visao()
            if v in (self.achados, self.lixo):
                return
            v.setCurrentIndex(i)
            v.selectionModel().select(i, v.selectionModel().ClearAndSelect | v.selectionModel().Rows)
            v.scrollTo(i)

    def quando_existir(self, caminhos, fazer, tentativas=50):
        """Espera o modelo enxergar os itens (cópias e pastas novas chegam com atraso) e então age."""
        prontos = all(os.path.lexists(c) for c in caminhos) and all(self.modelo.index(c).isValid() for c in caminhos)
        if prontos:
            return fazer()
        if tentativas:
            QTimer.singleShot(100, lambda: self.quando_existir(caminhos, fazer, tentativas - 1))

    def selecionar(self, caminhos):
        caminhos = [c for c in caminhos if c]
        if not caminhos or self.visao() in (self.achados, self.lixo):
            return
        self.marcar(caminhos[0])
        v = self.visao()
        for c in caminhos[1:]:
            i = self.modelo.index(c)
            if i.isValid():
                v.selectionModel().select(i, v.selectionModel().Select | v.selectionModel().Rows)

    def _reparar(self):
        """Após itens sumirem: a pasta aberta pode ter ido para a Lixeira, e uma coluna
        pode ter ficado sem pasta (o Qt passaria a mostrar o "/"). Volta para algo que existe."""
        if self.na_lixeira():
            return
        if not os.path.isdir(self.raiz):
            c = self.raiz
            while c != '/' and not os.path.isdir(c):
                c = os.path.dirname(c)
            return self.ir(c, False)
        if self.visao() is self.colunas:
            for col in self.colunas.findChildren(QAbstractItemView):
                if col is self.colunas or not col.isVisible():
                    continue
                r = col.rootIndex()
                if not r.isValid() or not os.path.isdir(self.modelo.filePath(r)) or \
                        not self.modelo.filePath(r).startswith(self.raiz):
                    atual = self.colunas.currentIndex()
                    self.colunas.setRootIndex(self.modelo.index(self.raiz))
                    if atual.isValid() and os.path.lexists(self.modelo.filePath(atual)) and \
                            self.modelo.filePath(atual).startswith(self.raiz + '/'):
                        self.colunas.setCurrentIndex(atual)
                    self.colunas.setFocus()
                    break
        self._rodape()

    def modo(self, n):
        self.modo_atual = n
        if not self.na_lixeira():
            self.pilha.setCurrentIndex(n)
        self.a_modos[n].setChecked(True)
        self.cfg.setValue('modo', n)
        if self.raiz:
            self._rodape()
        self._focar_lista()
        QTimer.singleShot(0, self._focar_lista)

    def ocultos(self):
        f = QDir.AllEntries | QDir.NoDotAndDotDot
        self.modelo.setFilter(f | QDir.Hidden if self.a_ocultos.isChecked() else f)

    # ---- busca
    def _parar_busca(self):
        if self.busca:
            self.busca.achou.disconnect()
            self.busca.requestInterruption()
            self.busca.wait()
            self.busca = None

    def buscar(self):
        self._parar_busca()
        termo = self.campo.text().strip()
        if len(termo) < 2:
            if self.visao() is self.achados:
                self.pilha.setCurrentIndex(self.modo_atual)
            return
        self.achados.clear()
        self.pilha.setCurrentWidget(self.achados)
        self.busca = Busca(self.aqui(), termo, self.a_ocultos.isChecked())
        self.busca.achou.connect(self._resultados)
        self.busca.start()

    def _resultados(self, lote):
        prov = QApplication.instance().provedor
        base = self.busca.raiz if self.busca else self.raiz
        for c in lote:
            rel = os.path.relpath(os.path.dirname(c), base)
            i = QListWidgetItem(prov.icon(QFileInfo(c)), os.path.basename(c) + ('' if rel == '.' else f'   —   {rel}'))
            i.setData(Qt.UserRole, c)
            i.setToolTip(c)
            self.achados.addItem(i)

    # ---- desfazer
    def _lembrar(self, acao):
        self.historia.append(acao)
        del self.historia[:-50]

    def _renomeou(self, antigo, novo):
        self._lembrar(('renomear', antigo, novo))
        QTimer.singleShot(0, lambda: self.quando_existir([novo], lambda: self.marcar(novo)))

    def desfazer(self):
        if not self.historia:
            return
        acao = self.historia.pop()
        tipo_ = acao[0]
        if tipo_ == 'renomear':
            _, antigo, novo = acao
            if os.path.lexists(novo) and not os.path.lexists(antigo) and kio('move', novo, antigo):
                self.quando_existir([antigo], lambda: self.marcar(antigo))
        elif tipo_ in ('criar', 'copiar'):  # desfazer uma criação manda o item criado para a Lixeira
            existentes = [c for c in acao[1] if os.path.lexists(c)]
            if existentes:
                kio('move', *existentes, LIXO)
        elif tipo_ == 'mover':
            for origem, destino in acao[1]:
                if os.path.lexists(destino) and not os.path.lexists(origem):
                    kio('move', destino, origem)
        elif tipo_ == 'lixeira':
            self._por_de_volta(list(acao[1]))

    def _por_de_volta(self, origens, voltaram=None, tentativas=30):
        """Desfaz ⌘⌫: põe de volta, pelo KIO, o item mais recente da Lixeira com cada caminho. O KIO move para a
        Lixeira em segundo plano: um ⌘Z logo depois espera (até ~3 s) os itens chegarem lá."""
        voltaram = voltaram or []
        itens = itens_lixeira()
        faltam = []
        for orig in origens:
            x = next((x for x in itens if x[2] == orig), None)  # o mais recente com esse caminho
            if x:
                if not restaurar(x[0], x[1], x[2]):
                    voltaram.append(orig)
            elif os.path.lexists(orig):
                faltam.append(orig)   # ainda a caminho da Lixeira
        if faltam and tentativas and self in Janela.abertas:
            return QTimer.singleShot(100, lambda: self._por_de_volta(faltam, voltaram, tentativas - 1))
        self.quando_existir(voltaram, lambda: (self.selecionar(voltaram), self._focar_lista()))

    # ---- operações
    def confirmar(self, texto):
        r = QMessageBox.warning(self, marca.nome('arquivos'), texto, QMessageBox.Cancel | QMessageBox.Ok, QMessageBox.Cancel)
        return r == QMessageBox.Ok

    def abrir(self):
        if self.na_lixeira():
            for x in self.lixo.selecionados()[:20]:
                kio('exec', x[0])
            return
        s = self.selecao()
        if len(s) == 1 and os.path.isdir(s[0]):
            return self.ir(s[0])
        self.abrir_arquivos(s)

    def abrir_arquivos(self, cs):
        """Abre no programa padrão; pacotes (zip, tar…) são expandidos ao lado, como no Mac."""
        pacotes = [c for c in cs if eh_pacote(c)]
        self.expandir(pacotes)
        for c in [c for c in cs if c not in pacotes][:20]:
            kio('exec', c)

    def expandir(self, pacotes):
        expandir(pacotes, self, lambda r: self in Janela.abertas and self.criados([r], 'criar'))

    def olhar(self):
        if self.olhada.isVisible():
            self.olhada.close()
        elif self.selecao():
            self.olhada.mostrar(self.selecao()[0])

    def informacoes(self):
        for c in (self.selecao() or [self.aqui()])[:5]:
            kio('openProperties', c)

    def _vista_do_item(self, i):
        """A lista que mostra o item: nas colunas é a coluna interna cuja pasta é a do item."""
        v = self.visao()
        if v is self.colunas:
            for col in v.findChildren(QAbstractItemView):
                if col is not v and col.rootIndex() == i.parent():
                    return col
        return v

    def renomear(self):
        if self.na_lixeira() or len(self.selecao()) != 1 or self.visao() is self.achados:
            return
        c = self.selecao()[0]
        i = self.modelo.index(c)
        v = self._vista_do_item(i)
        novo_atual = v.currentIndex() != i
        v.setCurrentIndex(i)
        v.scrollTo(i)
        self._cancelou_edicao = False

        def so_o_nome():  # como no Finder: seleciona o nome sem a extensão
            ed = QApplication.focusWidget()
            if isinstance(ed, QLineEdit) and ed is not self.campo:
                b, e = os.path.splitext(ed.text())
                ed.setSelection(0, len(b) if e and not os.path.isdir(c) and b else len(ed.text()))

        def editando():
            ed = QApplication.focusWidget()
            return isinstance(ed, QLineEdit) and ed is not self.campo and ed.isVisible()

        def editar():
            i2 = self.modelo.index(c)
            if not i2.isValid():
                return
            v2 = self._vista_do_item(i2)
            v2.setFocus()
            v2.edit(i2)
            QTimer.singleShot(0, so_o_nome)

        def vigiar(resta):
            # Nas colunas, selecionar uma pasta anima a rolagem e, no fim (~250 ms), passa o foco para outra coluna: o
            # editor perde o foco e fecha sozinho (Cmd+Shift+N na visão padrão não renomeava). Por ~1 s, se ele fechou
            # sem o nome mudar e a pasta continua selecionada, reabre.
            # Com um arquivo é igual quando ele ainda não era o item atual (⌘A logo ao abrir e Enter): a coluna de
            # prévia nasce, a rolagem anima e o editor fechava antes da primeira letra.
            if not resta or getattr(self, '_cancelou_edicao', False):
                return
            if not editando() and os.path.lexists(c) and self.visao() is self.colunas and c in self.selecao():
                editar()
            QTimer.singleShot(150, lambda: vigiar(resta - 1))
        editar()
        if self.visao() is self.colunas and (os.path.isdir(c) or novo_atual):
            QTimer.singleShot(150, lambda: vigiar(7))

    def nova_pasta(self, d=None):
        if self.na_lixeira():
            return
        d, nome, n = d or self.aqui(), 'pasta sem título', 2
        while os.path.lexists(os.path.join(d, nome)):
            nome, n = f'pasta sem título {n}', n + 1
        c = os.path.join(d, nome)
        try:
            os.mkdir(c)
        except OSError as e:
            return QMessageBox.warning(self, 'Nova Pasta', f'Não foi possível criar a pasta: {e.strerror}')
        self._lembrar(('criar', [c]))
        self.quando_existir([c], lambda: (self.marcar(c), self.renomear()))

    def _nome_livre(self, d, c, sufixo='cópia'):
        return nome_livre(d, c, sufixo)

    def criados(self, novos, acao='copiar'):
        """Itens novos (duplicar, atalho, zip, PDF): entram no Desfazer e ficam selecionados."""
        if novos:
            self._lembrar((acao, novos))
            self.quando_existir(novos, lambda: self.selecionar(novos), 300)

    def duplicar(self):
        self.criados(duplicar(self.selecao()))

    def copiar(self, recortar=False):
        s = self.selecao()
        if s:
            copiar_para_area(s, recortar)

    def colar(self, mover=False, destino=None):
        if self.na_lixeira():
            return
        m = QApplication.clipboard().mimeData()
        s = itens_na_area()
        if not s:
            return
        d = destino or self.aqui()
        if mover or bytes(m.data(CORTE)) == b'1':
            s = [c for c in s if os.path.dirname(c) != d and not (d + '/').startswith(c + '/')]
            if not s:
                return
            pares = [(c, os.path.join(d, os.path.basename(c))) for c in s]
            if kio('move', *s, d):
                QApplication.clipboard().clear()
                self._lembrar(('mover', pares))
                self.quando_existir([b for _, b in pares], lambda: self.selecionar([b for _, b in pares]))
        else:
            novos = []
            for c in s:
                if os.path.dirname(c) == d or os.path.lexists(os.path.join(d, os.path.basename(c))):
                    novo = self._nome_livre(d, c)  # na mesma pasta: "nome cópia"
                    kio('copy', c, novo)
                else:
                    novo = os.path.join(d, os.path.basename(c))
                    kio('copy', c, d)
                novos.append(novo)
            self._lembrar(('copiar', novos))
            self.quando_existir(novos, lambda: self.selecionar(novos))

    def lixeira(self):
        if self.na_lixeira():
            return self.lixo.apagar()
        s = self.selecao()
        if s:
            self.olhada.close()
            v = self.visao()
            v.selectionModel().clear()  # como no Finder, nada fica selecionado depois
            if kio('move', *s, LIXO):
                self._lembrar(('lixeira', s))

    def comprimir(self):
        s = self.selecao()
        if s:
            comprimir(s, lambda alvo, erro: QMessageBox.warning(self if self in Janela.abertas else None, 'Comprimir',
                                                                f'Não foi possível comprimir: {erro}')
                      if erro else self.comprimido(alvo), self)

    def comprimido(self, alvo):
        """Como no Mac: o .zip novo fica selecionado, com o nome pronto para trocar."""
        if self in Janela.abertas:
            self._lembrar(('criar', [alvo]))
            self.quando_existir([alvo], lambda: (self.marcar(alvo), self.renomear()))

    def renomear_lote(self, cs):
        feitos, _ = dialogo_renomear_lote(self, cs)
        for antigo, novo in feitos:
            self._lembrar(('renomear', antigo, novo))
        if feitos:
            self.quando_existir([b for _, b in feitos], lambda: self.selecionar([b for _, b in feitos]))

    def nova_pasta_com(self, cs):
        d = os.path.dirname(cs[0])
        novo = nome_sem_conflito(d, 'Nova Pasta com Itens')
        try:
            os.mkdir(novo)
        except OSError as e:
            return QMessageBox.warning(self, 'Nova Pasta', f'Não foi possível criar a pasta: {e.strerror}')
        pares = [(c, os.path.join(novo, os.path.basename(c))) for c in cs]
        kio('move', *cs, novo)
        self._lembrar(('criar', [novo]))
        self.quando_existir([novo] + [b for _, b in pares], lambda: (self.marcar(novo), self.renomear()))
        return novo

    # ---- ordenar e opções de visualização
    ORDENS = [('Nome', 0, Qt.AscendingOrder), ('Tipo', 2, Qt.AscendingOrder), ('Data da Última Abertura', None, None),
              ('Data de Adição', None, None), ('Data de Modificação', 3, Qt.DescendingOrder),
              ('Data de Criação', None, None), ('Tamanho', 1, Qt.DescendingOrder), ('Etiquetas', None, None)]

    def ordenar(self, coluna, sentido, salvar=True):
        self.lista.sortByColumn(coluna, Qt.SortOrder(sentido))
        if salvar:
            self.cfg.setValue('ordem_coluna', coluna)
            self.cfg.setValue('ordem_sentido', int(sentido))

    def ordem_atual(self):
        return self.lista.header().sortIndicatorSection()

    def tamanho_icones(self, lado, salvar=True):
        self.icones.setIconSize(QSize(lado, lado))
        self.icones.setGridSize(QSize(lado + 52, lado + 52))
        if salvar:
            self.cfg.setValue('tamanho_icones', lado)

    def opcoes_visualizacao(self):
        d = getattr(self, 'dialogo_opcoes', None)
        if d is None:
            d = self.dialogo_opcoes = QDialog(self, Qt.Tool)
            f = QFormLayout(d)
            self.op_tamanho = QSlider(Qt.Horizontal, minimum=32, maximum=128, singleStep=8)
            self.op_tamanho.valueChanged.connect(self.tamanho_icones)
            f.addRow('Tamanho dos ícones:', self.op_tamanho)
            self.op_ocultos = QCheckBox('Mostrar arquivos ocultos')
            self.op_ocultos.toggled.connect(lambda v: (self.a_ocultos.setChecked(v), self.ocultos()))
            f.addRow(self.op_ocultos)
        d.setWindowTitle(self.windowTitle())
        self.op_tamanho.setValue(self.icones.iconSize().width())
        self.op_ocultos.setChecked(self.a_ocultos.isChecked())
        d.show()
        d.raise_()

    def ejetar(self, c):
        remoto = SERV and SERV.montagem_de(c)
        if remoto:
            if self.raiz and (self.raiz == remoto or self.raiz.startswith(remoto + '/')):
                self.ir(CASA)
            return SERV.desmontar(remoto, executar)
        disco = next((d for _, d in self.discos if c == d or c.startswith(d + '/')), None)
        if not disco:
            return
        if self.raiz == disco or self.raiz.startswith(disco + '/'):
            self.ir(CASA)
        executar('udisksctl', 'unmount', '-b', bytes(QStorageInfo(disco).device()).decode())

    # ---- servidores de rede
    def _url_mapeada(self, raiz):
        """A URL mapeada cujo atalho em ~/Servidores aponta para esta montagem (ou None)."""
        base = SERV.pasta_links()
        cfg = SERV.Config()
        for m in cfg.mapeados():
            link = os.path.join(base, SERV._nome_arquivo(SERV.nome_exibicao(m['url'])))
            if os.path.islink(link) and os.readlink(link).rstrip('/').startswith(raiz):
                return m['url']
        return None

    def conectar(self, url=None, dialogo=False):
        """⌘K abre a janela Conectar ao Servidor; um servidor da Rede conecta direto (lista os volumes)."""
        if not SERV:
            return
        abrir = lambda c: (self.ir(c), self._preencher_lateral())  # noqa: E731
        if url and not dialogo:
            try:
                c = SERV.conectar_direto(url, self, abrir)
            except (ImportError, ValueError) as e:
                return QMessageBox.warning(self, 'Conectar ao Servidor', f'O GVFS não está disponível: {e}')
            self.conexoes = [x for x in self.conexoes if x.dialogo or x.fila] + [c]
            return
        d = SERV.DialogoConectar(pai=self, abrir=abrir)
        d.setAttribute(Qt.WA_DeleteOnClose)
        if url:
            d.endereco.setText(url)
        d.open()
        self.dialogo_conectar = d

    def menu_vazio(self, pasta_):
        """Área vazia da janela do Finder."""
        m = macmenu.Menu('', self)
        grav = os.access(pasta_, os.W_OK)
        m.item('Nova Pasta', lambda: self.nova_pasta(pasta_), ativo=grav)
        m.separador()
        m.item('Obter Informações', lambda: kio('openProperties', pasta_))
        n = len(itens_na_area())
        if n:
            m.separador()
            m.item('Colar Item' if n == 1 else f'Colar {n} Itens', lambda: self.colar(destino=pasta_), ativo=grav)
        m.separador()
        m.item('Usar Grupos', marcado=False, ativo=False)
        o = m.submenu('Ordenar Por')
        atual = self.ordem_atual()
        for t, col, sentido in self.ORDENS:
            o.item(t, (lambda col=col, sentido=sentido: self.ordenar(col, sentido)) if col is not None else None,
                   ativo=col is not None, marcado=col is not None and col == atual)
        m.item('Mostrar Opções de Visualização', self.opcoes_visualizacao)
        m.separador()
        s = m.submenu('Serviços')
        s.item('Nova Janela do Terminal na Pasta', lambda: terminal(pasta_))
        s.item('Nova Aba do Terminal na Pasta', lambda: terminal(pasta_, True))
        s.separador()
        s.item('Abrir no Dolphin', lambda: executar('dolphin', pasta_))
        return m

    def montar_menu(self, p):
        """O menu do botão direito no ponto p (coordenadas da área de itens), sem mostrar."""
        v = self.visao()
        if v is self.lixo:
            return self.lixo.montar_menu(p)  # p no espaço da lista da Lixeira
        if v is self.achados:
            it = v.itemAt(p)
            if it is None:
                return None
            if not it.isSelected():
                v.clearSelection()
                it.setSelected(True)
                v.setCurrentItem(it)
            return menu_arquivos(self.selecao(), self.ctx, self)
        i = v.indexAt(p)
        if i.isValid():
            i = i.sibling(i.row(), 0)
            c = self.modelo.filePath(i)
            if c not in self.selecao():   # como no Finder: o item clicado passa a ser a seleção
                self.marcar(c)
            s = self.selecao()
            return menu_arquivos(s if c in s else [c], self.ctx, self)
        pasta_ = self.aqui()
        if v is self.colunas:
            col = next((x for x in v.findChildren(QAbstractItemView) if x is not v and x.isVisible()
                        and x.parent() is v.viewport() and x.geometry().contains(p)), None)
            if col is not None and col.rootIndex().isValid():
                pasta_ = self.modelo.filePath(col.rootIndex())
                col.setFocus()
        else:
            v.selectionModel().clear()
        return self.menu_vazio(pasta_)

    def menu_contexto(self, p):
        v = self.visao()
        m = self.montar_menu(p)
        if m:
            m.setAttribute(Qt.WA_DeleteOnClose)
            m.mostrar(v.viewport().mapToGlobal(p))

    # ---- teclado
    def eventFilter(self, o, e):
        if e.type() == QEvent.MouseButtonPress and o is self.lateral.viewport():
            i = self.lateral.itemAt(e.pos())
            if i and i.data(DelegadoLateral.EJETAVEL) and \
                    DelegadoLateral.area_ejetar(self.lateral.visualItemRect(i)).contains(e.pos()):
                self.ejetar(i.data(Qt.UserRole))
                return True
        if e.type() == QEvent.FocusIn and o is self.campo and not self.campo.text() and \
                e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.OtherFocusReason):
            # A coluna com o foco sumiu (itens foram para a Lixeira, a pasta mudou): o Qt passa o foco ao próximo
            # widget, o campo Buscar, que engoliria ⌘Z, ⌘A e Enter. Como no Finder, o teclado fica na lista.
            QTimer.singleShot(0, self._focar_lista)
        if e.type() == QEvent.KeyPress and isinstance(o, QLineEdit) and o is not self.campo \
                and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            if e.key() == Qt.Key_Escape:
                self._cancelou_edicao = True    # Esc cancela de vez: o vigia não reabre o nome
            else:
                self._enter_edicao = e.timestamp()  # Enter que confirma um nome não pode reabrir a edição
        v = self.visao() if e.type() == QEvent.KeyPress else None
        if v and not e.modifiers() & ~Qt.KeypadModifier and isinstance(o, QAbstractItemView) and (o is v or v.isAncestorOf(o)):
            if e.key() == Qt.Key_Space:
                self.olhar()
                return True
            if e.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right) and v is not self.achados and not self.selecao():
                i = self.modelo.index(0, 0, self.modelo.index(self.raiz))
                if i.isValid():
                    v.setCurrentIndex(i)
                return True
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):  # como no Finder: Enter renomeia
                if getattr(self, '_enter_edicao', None) != e.timestamp():
                    self.renomear()
                return True
            if e.key() == Qt.Key_Escape and self.campo.text():
                self.campo.clear()
                return True
        return super().eventFilter(o, e)

    def closeEvent(self, e):
        QApplication.instance().removeEventFilter(self)
        self._parar_busca()
        self.modelo.fila.clear()
        self.modelo.fila.waitForDone(2000)
        self.cfg.setValue('tamanho', self.size())
        if self in Janela.abertas:
            Janela.abertas.remove(self)
        e.accept()


class ContextoJanela(Contexto):
    """As ações do menu de arquivo dentro de uma janela: seleção, Desfazer e edição do nome na lista."""

    def __init__(self, j):
        super().__init__()
        self.j = j

    def abrir(self, cs):
        if len(cs) == 1 and os.path.isdir(cs[0]):
            return self.j.ir(cs[0])
        self.j.abrir_arquivos(cs)

    def nova_aba(self, c):
        Janela(c).show()

    def lixeira(self, cs):
        self.j.olhada.close()
        self.j.visao().selectionModel().clear()
        if kio('move', *cs, LIXO):
            self.j._lembrar(('lixeira', cs))

    def renomear(self, cs):
        self.j.renomear() if len(cs) == 1 else self.j.renomear_lote(cs)

    def olhar(self, cs):
        self.j.olhada.mostrar(cs[0])

    def criados(self, cs, acao='copiar'):
        self.j.criados(cs, acao)

    def comprimido(self, alvo):
        self.j.comprimido(alvo)

    def nova_pasta_com(self, cs):
        return self.j.nova_pasta_com(cs)

    def avisar(self, texto):
        QMessageBox.warning(self.j, marca.nome('arquivos'), texto)


def menu_cli(x, y, caminhos, delegar=()):
    """`arquivos --menu-arquivo X Y caminho…`: o menu de arquivo do Finder em (X, Y) da tela, para a Mesa.
    Termina quando o menu fecha e o que ele abriu (diálogo, prévia, compressão) acaba."""
    caminhos = [os.path.abspath(os.path.expanduser(c)) for c in caminhos]
    caminhos = [c for c in caminhos if os.path.lexists(c)]
    if not caminhos:
        print('arquivos --menu-arquivo: nenhum caminho existe', file=sys.stderr)
        return 2
    app = QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    ctx = Contexto(delegar)
    m = menu_arquivos(caminhos, ctx)
    m.mostrar(QPoint(x, y))

    def talvez_sair():
        abertas = [w for w in app.topLevelWidgets() if w.isVisible() and not isinstance(w, QMenu)]
        if not TRABALHOS and not abertas:
            app.quit()
    t = QTimer(app, interval=400, timeout=talvez_sair)
    t.start()
    return app.exec_()


def expandir_cli(caminhos):
    """`arquivos --expandir pacote…`: o Utilitário de Compactação do Mac (o padrão para abrir zip, tar.gz, 7z…
    fora do app Arquivos, como na Mesa ou nos downloads do navegador). Só a janelinha de progresso, se demorar."""
    app = QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    cs = [QUrl(c).toLocalFile() if c.startswith('file:') else os.path.abspath(os.path.expanduser(c)) for c in caminhos]
    cs = [c for c in cs if eh_pacote(c)]
    if not cs:
        print('uso: arquivos --expandir pacote.zip|.tar.gz|.7z…', file=sys.stderr)
        return 2
    expandir(cs)

    def talvez_sair():
        abertas = [w for w in app.topLevelWidgets() if w.isVisible() and not isinstance(w, QMenu)]
        if not TRABALHOS and not abertas:
            app.quit()
    t = QTimer(app, interval=300, timeout=talvez_sair)
    t.start()
    return app.exec_()


# ---------------------------------------------------------------- "Mostrar na pasta" de outros programas

class Servico(QDBusAbstractAdaptor):
    Q_CLASSINFO('D-Bus Interface', 'org.freedesktop.FileManager1')

    def __init__(self, pai):
        super().__init__(pai)
        self.setAutoRelaySignals(False)

    def _abrir(self, uris, mostrar):
        for u in uris[:5]:
            c = LIXO if u.startswith('trash:') else QUrl(u).toLocalFile()
            if c == LIXO:
                j = Janela(LIXO)
                j.show()
                j.activateWindow()
            elif c:
                j = Janela(os.path.dirname(c), c) if mostrar else Janela(c)
                j.show()
                j.activateWindow()

    @pyqtSlot('QStringList', str)
    def ShowItems(self, uris, _id):
        self._abrir(uris, True)

    @pyqtSlot('QStringList', str)
    def ShowFolders(self, uris, _id):
        self._abrir(uris, False)

    @pyqtSlot('QStringList', str)
    def ShowItemProperties(self, uris, _id):
        for u in uris[:5]:
            kio('openProperties', u)


def main():
    # Aberto por outro programa (dock, gio, D-Bus) pode vir sem as variáveis da sessão KDE: sem elas o
    # Qt não carrega o tema do Plasma (ícones, modo escuro). Este programa só roda no Plasma.
    for k, v in (('XDG_CURRENT_DESKTOP', 'KDE'), ('KDE_FULL_SESSION', 'true'), ('KDE_SESSION_VERSION', '5')):
        os.environ.setdefault(k, v)
    # Sem isto, o PyQt encerra o programa a cada erro não tratado
    sys.excepthook = lambda *e: traceback.print_exception(*e)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setApplicationName('arquivos')
    app.setApplicationDisplayName(marca.nome('arquivos'))
    app.setDesktopFileName('arquivos')
    app.provedor = Icones()
    macmenu.instalar(app)  # menu de texto do Mac nos campos
    if '--menu-arquivo' in app.arguments():
        a = app.arguments()
        n = a.index('--menu-arquivo')
        delegar = next((x.split('=', 1)[1].split(',') for x in a if x.startswith('--delegar=')), ())
        try:
            x, y = int(a[n + 1]), int(a[n + 2])
        except (IndexError, ValueError):
            print('uso: arquivos --menu-arquivo X Y caminho… [--delegar=renomear,olhar,…]', file=sys.stderr)
            return 2
        return menu_cli(x, y, [c for c in a[n + 3:] if not c.startswith('--')], delegar)
    if '--expandir' in app.arguments():
        return expandir_cli([a for a in app.arguments()[1:] if not a.startswith('--')])
    args = [a for a in app.arguments()[1:] if not a.startswith('--')]
    if '--servico' in app.arguments():
        app.setQuitOnLastWindowClosed(False)
        alvo = QObject()
        Servico(alvo)
        s = QDBusConnection.sessionBus()
        s.registerObject('/org/freedesktop/FileManager1', alvo)
        if not s.registerService('org.freedesktop.FileManager1'):
            return 1
    else:
        for a in args[:10] or [CASA]:
            if a.startswith('trash:'):
                Janela(LIXO).show()
                continue
            c = QUrl(a).toLocalFile() if a.startswith('file:') else os.path.abspath(os.path.expanduser(a))
            (Janela(c) if os.path.isdir(c) else Janela(os.path.dirname(c), c)).show()
    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())
