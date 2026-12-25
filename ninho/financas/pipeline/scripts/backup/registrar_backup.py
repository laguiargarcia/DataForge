# registrar_backup.py — task `registrar` do job backup (DataForge df-fghwr): grava como a rodada do backup
# terminou em backup.json, na conexão avisos, que o painel do admin do ninho lê. Rodada boa: troca o último
# sucesso (quando terminou e o tamanho do zip mais novo de --destino, o desta rodada) e limpa a falha. Rodada
# com tarefa que falhou: mantém o último sucesso e grava quando falhou, o que fica até a próxima rodada boa
# limpar. O motor diz quais tarefas falharam (DATAFORGE_FAILED_TASKS). Roda no fim de toda rodada, depois do
# trip-wire backup_falhou, que é quem deixa a rodada `failed`: esta task só registra. Flat, top-to-bottom.
import argparse
from datetime import datetime, timezone
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--destino", required=True)   # a pasta dos zips, relativa à pasta de estado, como na task backup
args = parser.parse_args()

agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
status = read_backup_status()
if failed_tasks():
    status["falha"] = {"em": agora}
else:
    pasta = (_state_root() / args.destino).resolve()
    zips = sorted(pasta.glob("getfinance-[0-9]*Z.zip"))
    # O nome termina em Z: uma cópia renomeada à mão não é o zip desta rodada (df-x6b87).
    if not zips:   # o destino aqui difere do da task backup (job.yaml): sem isto o painel só veria em 8 dias
        raise SystemExit(f"registrar: nenhum zip em {pasta}; o destino é o mesmo da task backup?")
    status = {"ultimo_sucesso": {"em": agora, "bytes": zips[-1].stat().st_size}, "falha": None}
path = write_backup_status(status)
print(f"registrar: {'falha' if status['falha'] else 'sucesso'} do backup em {path.name}")
