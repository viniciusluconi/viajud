"""Escolhe o simulador de iPhone para os testes: o iOS mais novo instalado, de preferência um iPhone Pro.
Imprime o UDID. Uso: python3 ios/ci/simulador.py"""
import json
import subprocess
import sys

dispositivos = json.loads(subprocess.check_output(["xcrun", "simctl", "list", "devices", "available", "-j"]))["devices"]
candidatos = []
for runtime, lista in dispositivos.items():
    if ".iOS-" not in runtime:
        continue
    versao = tuple(int(x) for x in runtime.rsplit("iOS-", 1)[1].split("-") if x.isdigit())
    for d in lista:
        nome = d["name"]
        if nome.startswith("iPhone"):
            preferido = "Pro" in nome and "Max" not in nome
            candidatos.append((versao, preferido, nome, d["udid"]))
if not candidatos:
    sys.exit("Nenhum simulador de iPhone disponível.")
versao, _, nome, udid = max(candidatos)
print(f"Simulador: {nome} (iOS {'.'.join(map(str, versao))})", file=sys.stderr)
print(udid)
