"""
Leitura de arquivos .dbc do DATASUS em Python puro (sem compilador C).

.dbc = DBF (dBase) com o corpo comprimido pelo algoritmo PKWare DCL "implode".
O descompressor abaixo é um port do blast.c (zlib/contrib/blast, Mark Adler).
Substitui o PySUS/pyreaddbc, que não instala no Windows sem Visual C++.
"""
from __future__ import annotations

import time
from ftplib import FTP
from pathlib import Path

import numpy as np
import pandas as pd

FTP_HOST = "ftp.datasus.gov.br"
SIH_DIR = "/dissemin/publicos/SIHSUS/200801_/Dados"

# ----------------------------------------------------------------- download

def baixar_sih(tipo: str, uf: str, ano: int, mes: int, destino: Path) -> Path:
    """Baixa um arquivo do SIH (ex.: RDRJ2401.dbc) se ainda não existir."""
    nome = f"{tipo}{uf}{ano % 100:02d}{mes:02d}.dbc"
    destino.mkdir(parents=True, exist_ok=True)
    alvo = destino / nome
    if alvo.exists() and alvo.stat().st_size > 0:
        return alvo
    for tentativa in range(3):
        try:
            with FTP(FTP_HOST, timeout=120) as ftp:
                ftp.login()
                ftp.cwd(SIH_DIR)
                tmp = alvo.with_suffix(".part")
                with open(tmp, "wb") as fh:
                    ftp.retrbinary(f"RETR {nome}", fh.write)
                tmp.replace(alvo)
            return alvo
        except Exception as e:  # FTP do DATASUS é instável
            print(f"  falha ao baixar {nome} ({e}); tentativa {tentativa + 1}/3")
            time.sleep(10)
    raise RuntimeError(f"Não foi possível baixar {nome}")

# ------------------------------------------------------- blast (PKWare DCL)

_MAXBITS = 13
_LITLEN = bytes([11, 124, 8, 7, 28, 7, 188, 13, 76, 4, 10, 8, 12, 10, 12, 10, 8, 23, 8,
                 9, 7, 6, 7, 8, 7, 6, 55, 8, 23, 24, 12, 11, 7, 9, 11, 12, 6, 7, 22, 5,
                 7, 24, 6, 11, 9, 6, 7, 22, 7, 11, 38, 7, 9, 8, 25, 11, 8, 11, 9, 12,
                 8, 12, 5, 38, 5, 38, 5, 11, 7, 5, 6, 21, 6, 10, 53, 8, 7, 24, 10, 27,
                 44, 253, 253, 253, 252, 252, 252, 13, 12, 45, 12, 45, 12, 61, 12, 45,
                 44, 173])
_LENLEN = bytes([2, 35, 36, 53, 38, 23])
_DISTLEN = bytes([2, 20, 53, 230, 247, 151, 248])
_BASE = [3, 2, 4, 5, 6, 7, 8, 9, 10, 12, 16, 24, 40, 72, 136, 264]
_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8]


def _tabela(rep: bytes) -> list[tuple[int, int]]:
    """Monta tabela de lookup (13 bits espiados -> (símbolo, nº de bits))."""
    lengths = []
    for b in rep:
        lengths += [b & 15] * ((b >> 4) + 1)
    count = [0] * (_MAXBITS + 1)
    for ln in lengths:
        count[ln] += 1
    # códigos canônicos (mesma ordem do blast.c: por comprimento, depois símbolo)
    simbolos = sorted((ln, s) for s, ln in enumerate(lengths) if ln)
    tabela: list = [None] * (1 << _MAXBITS)
    code = 0
    prev_len = simbolos[0][0]
    for ln, s in simbolos:
        code <<= (ln - prev_len)
        prev_len = ln
        # bits lidos em sequência (MSB do código primeiro), invertidos no fluxo
        raw = 0
        for i in range(ln):
            bit = (code >> (ln - 1 - i)) & 1
            raw |= (bit ^ 1) << i
        for alto in range(1 << (_MAXBITS - ln)):
            tabela[raw | (alto << ln)] = (s, ln)
        code += 1
    return tabela


_LITCODE = _tabela(_LITLEN)
_LENCODE = _tabela(_LENLEN)
_DISTCODE = _tabela(_DISTLEN)


def blast(data: bytes) -> bytes:
    """Descomprime um fluxo PKWare DCL implode."""
    n = len(data)
    pos = 0
    bitbuf = 0
    bitcnt = 0
    out = bytearray()

    def need(k):
        nonlocal pos, bitbuf, bitcnt
        while bitcnt < k:
            byte = data[pos] if pos < n else 0
            pos += 1
            bitbuf |= byte << bitcnt
            bitcnt += 8

    def bits(k):
        nonlocal bitbuf, bitcnt
        need(k)
        v = bitbuf & ((1 << k) - 1)
        bitbuf >>= k
        bitcnt -= k
        return v

    def decode(tab):
        nonlocal bitbuf, bitcnt
        need(_MAXBITS)
        s, ln = tab[bitbuf & 0x1FFF]
        bitbuf >>= ln
        bitcnt -= ln
        return s

    lit = bits(8)
    if lit > 1:
        raise ValueError("cabeçalho blast inválido (lit)")
    dic = bits(8)
    if dic < 4 or dic > 6:
        raise ValueError("cabeçalho blast inválido (dict)")

    while True:
        if bits(1):
            sym = decode(_LENCODE)
            length = _BASE[sym] + bits(_EXTRA[sym])
            if length == 519:
                break
            sh = 2 if length == 2 else dic
            dist = (decode(_DISTCODE) << sh) + bits(sh) + 1
            ini = len(out) - dist
            if ini < 0:
                raise ValueError("distância inválida no fluxo blast")
            if dist >= length:
                out += out[ini:ini + length]
            else:
                for i in range(length):
                    out.append(out[ini + i])
        else:
            out.append(decode(_LITCODE) if lit else bits(8))
        if pos > n + 4:
            raise ValueError("fluxo blast truncado")
    return bytes(out)


def dbc_para_dbf(caminho: Path) -> bytes:
    raw = Path(caminho).read_bytes()
    header_len = raw[8] | (raw[9] << 8)
    return raw[:header_len] + blast(raw[header_len + 4:])

# --------------------------------------------------------------------- DBF

def ler_dbf(dbf: bytes, colunas: list[str] | None = None) -> pd.DataFrame:
    """Lê DBF como texto (str). Conversão de tipos fica para o pipeline."""
    nrec = int.from_bytes(dbf[4:8], "little")
    hlen = int.from_bytes(dbf[8:10], "little")
    rlen = int.from_bytes(dbf[10:12], "little")
    campos = []
    off = 1  # byte 0 do registro = flag de deleção
    p = 32
    # alguns arquivos (ex.: CNES) não trazem o terminador 0x0D: para pelo tamanho do cabeçalho
    while p + 32 <= hlen and dbf[p] not in (0x0D, 0x00):
        nome = dbf[p:p + 11].split(b"\x00")[0].decode("latin-1").strip()
        tam = dbf[p + 16]
        campos.append((nome, off, tam))
        off += tam
        p += 32
    corpo = np.frombuffer(dbf, dtype=np.uint8, count=nrec * rlen, offset=hlen)
    corpo = corpo.reshape(nrec, rlen)
    ativos = corpo[:, 0] != ord("*")
    dados = {}
    for nome, o, tam in campos:
        if colunas is not None and nome not in colunas:
            continue
        col = np.ascontiguousarray(corpo[ativos, o:o + tam]).view(f"S{tam}").ravel()
        dados[nome] = pd.Series(col).str.decode("latin-1").str.strip()
    return pd.DataFrame(dados)


def ler_dbc(caminho: Path, colunas: list[str] | None = None) -> pd.DataFrame:
    return ler_dbf(dbc_para_dbf(caminho), colunas)
