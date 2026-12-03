"""Reproduz a Tabela 6 do artigo (principais indicadores das quatro etapas) a partir dos dados brutos do repositório.

Uso: python scripts/tabela6.py
Lê dados/ensaios/etapa-{0,A,B1,B2}/ (resultados.csv, cpu.csv, portal.csv) e dados/seguranca/etapa-*/resumo.json e grava:
  dados/analise/tabela6.md            a tabela, como no artigo (vírgula decimal)
  dados/analise/tabela6.csv           a mesma tabela, um valor por célula, com o p ajustado por Holm de cada comparação
  dados/analise/tabela6_repeticoes.csv  planilha com os 30 valores de cada repetição dos indicadores de desempenho,
                                      para conferir as médias em qualquer planilha eletrônica
O asterisco marca diferença significativa em relação à etapa anterior: teste t de Welch com os p bicaudais ajustados
por Holm entre as 356 métricas de cada par de etapas (as mesmas funções de analisar.py). O RTT p95 de cada repetição é
o 19º menor dos 20 RTTs do fping (ensaio.py, posto mais próximo, sem os pacotes perdidos); a tabela mostra a média dos
30 valores. Sem dependências externas.
"""
import csv, json, pathlib, statistics, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from analisar import ENS, OUT, RAIZ, _amostras, holm, welch   # noqa: E402

ETAPAS = ['0', 'A', 'B1', 'B2']
SEG = RAIZ / 'dados' / 'seguranca'
# indicador -> lista de (chave em _amostras, casas decimais, sufixo); vários itens = valores separados por " / "
DESEMPENHO = [
    ('TCP na LAN (Mbit/s)', [(('LAN-matriz', 'tcp', '', 'vazao_mbps'), 1, '')]),
    ('RTT na LAN, média / p95 (ms)', [(('LAN-matriz', 'latencia', '', 'rtt_medio_ms'), 2, ''),
                                      (('LAN-matriz', 'latencia', '', 'rtt_p95_ms'), 2, '')]),
    ('UDP 64 B na LAN (Mbit/s)', [(('LAN-matriz', 'udp', '64', 'vazao_mbps'), 1, '')]),
    ('TCP matriz–filial 1 / 2 (Mbit/s)', [(('matriz-filial1', 'tcp', '', 'vazao_mbps'), 2, ''),
                                          (('matriz-filial2', 'tcp', '', 'vazao_mbps'), 2, '')]),
    ('TCP filial 1–filial 2 (Mbit/s)', [(('filial1-filial2', 'tcp', '', 'vazao_mbps'), 2, '')]),
    ('RTT matriz–filial 1 / 2 (ms)', [(('matriz-filial1', 'latencia', '', 'rtt_medio_ms'), 1, ''),
                                      (('matriz-filial2', 'latencia', '', 'rtt_medio_ms'), 1, '')]),
    ('RTT filial 1–filial 2 (ms)', [(('filial1-filial2', 'latencia', '', 'rtt_medio_ms'), 1, '')]),
    ('UDP 64 B matriz–filial 2: vazão (Mbit/s) / perda', [(('matriz-filial2', 'udp', '64', 'vazao_mbps'), 2, ''),
                                                          (('matriz-filial2', 'udp', '64', 'perda_pct'), 0, '%')]),
    ('CPU do switch de núcleo, TCP na LAN', [(('LAN-matriz', 'tcp', '', 'cpu_pct:SW-CORE'), 1, '')]),
    ('CPU do firewall da matriz, TCP na LAN', [(('LAN-matriz', 'tcp', '', 'cpu_pct:FW-HQ'), 1, '')]),
    ('CPU do firewall da matriz, filial 1–filial 2: TCP / 64 B', [(('filial1-filial2', 'tcp', '', 'cpu_pct:FW-HQ'), 1, ''),
                                                                  (('filial1-filial2', 'udp', '64', 'cpu_pct:FW-HQ'), 1, '')]),
]


def br(x, casas):
    return f'{x:.{casas}f}'.replace('.', ',')


def familia(ea, eb):
    """p ajustado por Holm de cada métrica da comparação eb × ea (mesma família de 356 métricas de analisar.py)."""
    A, B = _amostras(ENS / f'etapa-{ea}'), _amostras(ENS / f'etapa-{eb}')
    chaves, ps = [], []
    for k in sorted(set(A) & set(B)):
        w = welch(A[k], B[k])
        if w:
            chaves.append(k); ps.append(w['p'])
    return dict(zip(chaves, holm(ps))), len(chaves)


def main():
    amostras = {e: _amostras(ENS / f'etapa-{e}') for e in ETAPAS}
    holm_ant = {}
    for ea, eb in zip(ETAPAS, ETAPAS[1:]):
        holm_ant[eb], n = familia(ea, eb)
        print(f'etapa {eb} × etapa {ea}: {n} métricas na família de Holm')
    linhas_md = ['| Indicador | 0 | A | B1 | B2 |', '|---|---|---|---|---|']
    linhas_csv, planilha = [], []
    for nome, itens in DESEMPENHO:
        celulas = []
        for e in ETAPAS:
            partes = []
            for chave, casas, suf in itens:
                vals = [x for x in amostras[e][chave] if x is not None]
                m = statistics.mean(vals)
                ph = holm_ant.get(e, {}).get(chave)
                partes.append(br(m, casas) + suf + ('*' if ph is not None and ph < 0.05 else ''))
                linhas_csv.append([nome, e, '|'.join(chave), len(vals), f'{m:.4f}', '' if ph is None else f'{ph:.4g}'])
                planilha.append([e, '|'.join(chave)] + [f'{x:.3f}' for x in vals])
            celulas.append(' / '.join(partes))
        linhas_md.append(f'| {nome} | ' + ' | '.join(celulas) + ' |')
    # segurança: a partir do host comprometido da matriz (nas etapas B, sem sessão no portal)
    seg = {e: json.loads((SEG / f'etapa-{e}' / 'resumo.json').read_text(encoding='utf-8'))['origens']['HOST-INVADIDO']
           for e in ETAPAS}
    for nome, f in [('Equipamentos alcançáveis (de 16)', lambda s: str(len(s['equipamentos_alcancaveis']))),
                    ('Serviços expostos (de gerência)', lambda s: f"{s['servicos_por_equipamento']} ({s['servicos_de_gerencia_por_equipamento']})"),
                    ('Servidores alcançáveis (de 2)', lambda s: str(len(s['servidores_alcancaveis_com_servico']))),
                    ('CVEs associadas às versões', lambda s: str(s['vulnerabilidades_por_equipamento_total']))]:
        linhas_md.append(f'| {nome} | ' + ' | '.join(f(seg[e]) for e in ETAPAS) + ' |')
        linhas_csv += [[nome, e, 'seguranca/resumo.json', '', f(seg[e]), ''] for e in ETAPAS]
    portal = []
    for e in ETAPAS:
        arq = ENS / f'etapa-{e}' / 'portal.csv'
        if arq.exists():
            with open(arq, encoding='utf-8') as fh:
                t = [float(r['t_login_ms']) for r in csv.DictReader(fh) if r['login_ok'] == 'sim']
            portal.append(br(statistics.median(t), 0))
            linhas_csv.append(['Autenticação no portal (ms, mediana)', e, 'portal.csv|t_login_ms', len(t), f'{statistics.median(t):.2f}', ''])
        else:
            portal.append('—')
    linhas_md.append('| Autenticação no portal (ms, mediana) | ' + ' | '.join(portal) + ' |')
    nota = ('\nMédias de 30 repetições; CPU em % de um núcleo. * Diferença significativa em relação à etapa anterior '
            '(teste de Welch com ajuste de Holm, 5%).')
    (OUT / 'tabela6.md').write_text('# Tabela 6 – Principais indicadores das quatro etapas\n\n' + '\n'.join(linhas_md) + '\n' + nota + '\n', encoding='utf-8')
    with open(OUT / 'tabela6.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh); w.writerow(['indicador', 'etapa', 'origem', 'n', 'valor', 'p_holm_vs_etapa_anterior']); w.writerows(linhas_csv)
    with open(OUT / 'tabela6_repeticoes.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh); w.writerow(['etapa', 'metrica'] + [f'rep{i}' for i in range(1, 31)]); w.writerows(planilha)
    print('\n'.join(linhas_md))
    print(f'-> {OUT / "tabela6.md"}, tabela6.csv e tabela6_repeticoes.csv')


if __name__ == '__main__':
    main()
