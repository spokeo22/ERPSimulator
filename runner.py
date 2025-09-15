"""
Runner CLI per eseguire la simulazione, stampare KPI e condurre analisi what-if.

Uso tipico:
  python runner.py --scenario base --kpi
  python runner.py --scenario all
  python runner.py --scenario base --whatif --prodotto "Giacca leggera" --fase Cucitura --moltiplicatori 1.0 1.1 1.2 1.3 1.5
  python runner.py --scenario base --seed 42 --no-verbose
"""

import argparse
from typing import Optional, Tuple

from simulatore import (
    _rng,
    Scenario, Fase,
    genera_quantita_totali,
    genera_quantita_per_taglia,
    genera_parametri_fasi_base,
    genera_parametri_tessuto_base,
    genera_costi_orari_fasi,
    genera_costo_orario_tessitura,
    applica_scenario_tempi,
    simula_lotto,
    calcola_kpi_utilizzo,
    identifica_collo_di_bottiglia,
    stampa_cruscotto_kpi,
    analisi_what_if_capacita,
    stampa_confronto_what_if,
)


def parse_args() -> argparse.Namespace:
    """Parser degl argomenti CLI."""
    parser = argparse.ArgumentParser(
        description="Simulatore produzione: scenari, KPI, analisi what-if capacità.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument("--scenario", choices=["base", "critico", "ottimizzato", "all"], default="base",
                        help="Scenario da eseguire (o 'all' per tutti).")
    parser.add_argument("--seed", type=int, default=42, help="Seed RNG per riproducibilità (usa lo stesso per ottenere stessi risultati)")
    parser.add_argument("--q-min", type=int, default=80, help="Quantità minima per prodotto.")
    parser.add_argument("--q-max", type=int, default=220, help="Quantità massima per prodotto.")
    parser.add_argument("--no-verbose", action="store_true", help="Output compatto (niente dettaglio fasi)")

    # KPI
    parser.add_argument("--kpi", action="store_true", help="Calcola e stampa KPI/collo di bottiglia.")

    # What-if
    parser.add_argument("--whatif", action="store_true", help="Esegui analisi what-if sulla capacità.")
    parser.add_argument("--prodotto", type=str, default=None, help="Prodotto target (o ometti per tutti).")
    parser.add_argument("--fase", type=str, default=None,
                        choices=[f.name for f in Fase] + [f.value for f in Fase],
                        help="Fase target (Enum es. 'CUCITURA' o etichetta es. 'Cucitura').")
    parser.add_argument("--moltiplicatori", type=float, nargs="+",
                        default=[0.8, 1.0, 1.1, 1.2, 1.3, 1.5],
                        help="Moltiplicatori di capacità (pezzi/giorno).")

    return parser.parse_args()


def _to_enum_fase(val: Optional[str]) -> Optional[Fase]:
    """
    Converte la stringa in Enum Fase accettando sia il nome enum ('CUCITURA') sia l'etichetta ('Cucitura').
    """
    if val is None:
        return None
    try:
        return Fase[val.upper()]
    except KeyError:
        pass
    for f in Fase:
        if f.value.lower() == val.lower():
            return f
    raise ValueError(f"Fase non riconosciuta: {val}. Usa uno tra: {[f.value for f in Fase]}.")


def esegui_scenario(
    scenario: Scenario,
    seed: int,
    qmin: int,
    qmax: int,
    verbose: bool = True,
):
    """
    Esegue un singolo scenario: genera lotto, applica scenario ai TEMPI, simula e ritorna il contesto.
    """
    rng = _rng(seed)

    # Lotto
    q_tot = genera_quantita_totali(rng, q_min=qmin, q_max=qmax)
    q_taglie = genera_quantita_per_taglia(rng, q_tot)

    # Parametri BASE e costi
    pf_base = genera_parametri_fasi_base(rng)
    pt_base = genera_parametri_tessuto_base(rng)
    costi_fasi = genera_costi_orari_fasi(rng)
    costo_tess = genera_costo_orario_tessitura(rng)

    # scenario applicato solo sui TEMPI (scarti/stock/capacità/prezzi restano fissi per confronto coerente).
    pf, pt = applica_scenario_tempi(rng, pf_base, pt_base, scenario)
    esito = simula_lotto(q_taglie, pf, pt, costi_fasi, costo_tess, verbose=verbose)

    return {
        "rng": rng,
        "quantita_per_taglia": q_taglie,
        "pf_base": pf_base,
        "pt_base": pt_base,
        "costi_fasi": costi_fasi,
        "costo_tessitura": costo_tess,
        "pf": pf,
        "pt": pt,
        "esito": esito,
    }

def _sanity_checks(q_min: int, q_max: int) -> None:
    # controlli rapidi su range quantità
    assert q_min > 0 and q_max >= q_min, \
        "Range quantità non valido: q_min deve essere >0 e q_max >= q_min."

def main() -> None:
    args = parse_args()
    verbose = not args.no_verbose

    _sanity_checks(args.q_min, args.q_max)

    if args.scenario == "all":
        for nome in ("base", "critico", "ottimizzato"):
            print("\n" + "=" * 76)
            print(f"SCENARIO: {nome.upper()}")
            print("=" * 76)
            _ = esegui_scenario(Scenario(nome), args.seed, args.q_min, args.q_max, verbose=verbose)
    else:
        scenario = Scenario(args.scenario)
        print("\n" + "=" * 76)
        print(f"SCENARIO: {scenario.value.upper()}")
        print("=" * 76)
        contesto = esegui_scenario(scenario, args.seed, args.q_min, args.q_max, verbose=verbose)

        if args.kpi:
            print("\n" + "=" * 76)
            print("KPI E COLLO DI BOTTIGLIA")
            print("=" * 76)
            kpi = calcola_kpi_utilizzo(contesto["quantita_per_taglia"], contesto["pf"], contesto["esito"])
            stampa_cruscotto_kpi(kpi, top_n=12)
            prod_bneck, fase_bneck, u = identifica_collo_di_bottiglia(kpi)
            print(f"\nCollo di bottiglia: {prod_bneck} – {fase_bneck.value} (utilizzo={u:0.2f})")

        if args.whatif:
            try:
                f_enum = _to_enum_fase(args.fase)
            except ValueError as e:
                print(f"[ERRORE] {e}")
                return
            risultati = analisi_what_if_capacita(
                rng=contesto["rng"],
                quantita_per_taglia=contesto["quantita_per_taglia"],
                parametri_fasi_base=contesto["pf_base"],
                parametri_tessuto_base=contesto["pt_base"],
                costi_orari_fasi=contesto["costi_fasi"],
                costo_orario_tessitura=contesto["costo_tessitura"],
                scenario=scenario,
                prodotto_target=args.prodotto,
                fase_target=f_enum,
                moltiplicatori_capacita=tuple(args.moltiplicatori),
                verbose=False,
            )
            stampa_confronto_what_if(contesto["esito"], risultati)


if __name__ == "__main__":
    main()



"""
Tabella per parametri
| Parametro          | Valori ammessi                                     | Descrizione breve                                                                    |
| ------------------ | -------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `--scenario`       | `base`, `critico`, `ottimizzato`, `all`            | Seleziona lo scenario da simulare. Con `all` esegue tutti e tre sullo stesso lotto.  |
| `--seed`           | intero positivo / omesso                           | Seed RNG per risultati ripetibili. Se omesso, il lotto varia casualmente a ogni run. |
| `--q-min`          | intero > 0                                         | Quantità minima casuale per prodotto. Default: 80.                                   |
| `--q-max`          | intero > `--q-min`                                 | Quantità massima casuale per prodotto. Default: 220.                                 |
| `--no-verbose`     | flag (senza valori)                                | Output compatto: mostra solo i totali, senza dettagli di ogni fase.                  |
| `--kpi`            | flag (senza valori)                                | Calcola e stampa i KPI di utilizzo delle fasi e identifica il collo di bottiglia.    |
| `--whatif`         | flag (senza valori)                                | Attiva l'analisi “what-if” sulla capacità giornaliera.                               |
| `--prodotto`       | stringa (es. `"Giacca leggera"`)                   | Prodotto target del what-if. Se omesso, agisce su tutti i prodotti.                  |
| `--fase`           | stringa (es. `Cucitura`, `Taglio`, `Stampa`, ecc.) | Fase target del what-if. Se omessa, agisce su tutte le fasi.                         |
| `--moltiplicatori` | lista di decimali (es. `0.8 1.0 1.2 1.5`)          | Fattori di scala per la capacità giornaliera. Default: `0.8 1.0 1.1 1.2 1.3 1.5`.    |
"""