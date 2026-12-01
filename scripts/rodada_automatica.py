#!/usr/bin/env python3
"""Rodada agendada de ponta a ponta, num único comando, para que a tarefa agendada peça uma só permissão.

Calendário: sábados alternados, a cada 14 dias, a partir de 12/12/2026. A rodada é devida quando a última
rodada publicada é anterior ao sábado de coleta mais recente. Se o computador estiver desligado no sábado, a
rodada sai na próxima vez que a tarefa rodar; uma rodada feita à mão depois do sábado devido conta como a dele.

Passos: sincroniza (git pull --ff-only); confere se a rodada é devida; roda scripts/rodada.py; confere o
resultado (só arquivos esperados, sem processo nem vara, sem números de processo); publica (commit e push);
imprime o resumo da rodada e as praças dos próximos 14 dias.

Uso: python3 scripts/rodada_automatica.py [--forcar] [--sem-push]
Saída: 0 = publicada ou não devida; 2 = alterações não commitadas (nada feito); 3 = coleta suspeita;
4 = conferência falhou; 5 = erro na execução; 6 = falha ao sincronizar ou ao publicar.
Nos códigos 3, 4 e 5 as alterações da rodada são desfeitas.
"""
import csv
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PRIMEIRO_SABADO = date(2026, 12, 12)
INTERVALO = 14
PERMITIDOS = ("mapa/", "docs/", "scripts/serie_rodadas.py")
NUM_PROCESSO = re.compile(r"[0-9]{7}-[0-9]{2}\.[0-9]{4}\.[0-9]\.[0-9]{2}\.[0-9]{4}|[0-9]{20}")


def git(*args, check=True):
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, check=check)


def sabado_devido(hoje):
    """Sábado de coleta mais recente que não é posterior a hoje; None antes do primeiro."""
    if hoje < PRIMEIRO_SABADO:
        return None
    return PRIMEIRO_SABADO + timedelta(days=(hoje - PRIMEIRO_SABADO).days // INTERVALO * INTERVALO)


def pracas_proximas(dias=14):
    hoje = date.today()
    with (RAIZ / "docs" / "observacao-pracas.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            d = datetime.strptime(r["data"], "%d/%m/%Y").date()
            if hoje <= d <= hoje + timedelta(days=dias):
                yield r


def main():
    forcar, sem_push = "--forcar" in sys.argv, "--sem-push" in sys.argv
    sujos = git("status", "--short", "--untracked-files=no").stdout.strip()
    if sujos:
        print("Há alterações não commitadas no repositório. Nada foi feito.\n" + sujos)
        return 2
    if not sem_push and git("pull", "--ff-only", check=False).returncode:
        print("Falha ao sincronizar com o GitHub (git pull --ff-only). Nada foi feito.")
        return 6

    ultima = date.fromisoformat(git("log", "-1", "--format=%cs", "--grep=^Atualiza dados:").stdout.strip())
    devido = sabado_devido(date.today())
    if not forcar and (devido is None or ultima >= devido):
        proximo = devido + timedelta(days=INTERVALO) if devido else PRIMEIRO_SABADO
        print(f"Rodada não devida: última em {ultima:%d/%m/%Y}; próxima no sábado {proximo:%d/%m/%Y}.")
        return 0

    exec_ = subprocess.run([sys.executable, "scripts/rodada.py"], cwd=RAIZ, capture_output=True, text=True)
    saida = exec_.stdout + exec_.stderr
    if exec_.returncode:
        git("restore", ".")
        motivo = "coleta suspeita" if exec_.returncode == 3 else f"erro (código {exec_.returncode})"
        print(f"Rodada não publicada: {motivo}. Alterações desfeitas. Últimas linhas:\n" +
              "\n".join(saida.strip().splitlines()[-12:]))
        return 3 if exec_.returncode == 3 else 5

    falhas = []
    mudados = [l[3:] for l in git("status", "--porcelain", "--untracked-files=no").stdout.splitlines()]
    fora = [m for m in mudados if not m.startswith(PERMITIDOS)]
    if fora:
        falhas.append(f"arquivos fora do esperado: {', '.join(fora)}")
    if any(k in l for l in json.loads((RAIZ / "mapa/judicial.json").read_text())["lotes"] for k in ("processo", "vara")):
        falhas.append("mapa/judicial.json traz processo ou vara")
    if NUM_PROCESSO.search(git("diff").stdout):
        falhas.append("o diff contém número de processo")
    if falhas:
        git("restore", ".")
        print("Rodada não publicada: " + "; ".join(falhas) + ". Alterações desfeitas.")
        return 4

    m = re.search(r"^MENSAGEM DE COMMIT: (.+)$", saida, re.M)
    git("add", "mapa", "docs", "scripts/serie_rodadas.py")
    git("commit", "-q", "-m", m.group(1), "-m", "Rodada automática quinzenal (scripts/rodada_automatica.py).")
    publicada = sem_push or git("push", "-q", "origin", "main", check=False).returncode == 0

    i = saida.find("=== RESUMO DA RODADA ===")
    print(saida[i:].replace("MENSAGEM DE COMMIT", "Commit").strip())
    print("\nPublicação:", "feita (mapa em https://fernandochavesc.github.io/tcc-mba/mapa/)" if publicada and not sem_push
          else "commit local, sem push" if sem_push else "FALHOU no push; o commit ficou local e sobe na próxima rodada")
    print("\nPraças dos próximos 14 dias:")
    for r in pracas_proximas():
        print(f"  {r['data']} {r['hora']} | {r['bairro']} | {r['tipo']} | {r['praca']}ª praça | {r['link']}")
    return 0 if publicada else 6


if __name__ == "__main__":
    sys.exit(main())
