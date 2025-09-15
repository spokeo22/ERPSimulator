"""
Simulatore di processo produttivo (settore secondario - tessile/abbigliamento)
=============================================================================
Punti principali:
- 6 prodotti: T-shirt, Polo, Felpa con cappuccio, Pantaloni sportivi, Camicia, Giacca leggera.
- Lavorazioni prodotto: diverse fasi a seconda del capo (stampa per T-shirt/Polo/Felpa, ricamo per gli altri;
  confezionamento solo per Camicia/Giacca).
- Taglie (S, M, L, XL, XXL) con distribuzione di domanda realistica (es: XXL meno richiesta) e fattori minimi su scarto/tempi.
- Tessuto: calcolo fabbisogno con scarti, stock, eventuale produzione interna di tessuto (tempo, capacità e costo orario).
- Scenari (base/critico/ottimizzato): variano SOLTANTO i tempi (imprevisti/efficientamenti); % scarto/stock/capacità e prezzi restano fissi.
- Costi: €/m per materiale tessuto; €/h per ogni fase di lavorazione e per la tessitura interna.
- Output simulazione: tempi (ore), giorni (collo di bottiglia) e costi (per fase/prodotto e totali).
- KPI: utilizzo reparti (giorni_fase / giorni_limite) e individuazione del collo di bottiglia.
- What-if: analisi dell'impatto di variazioni della capacità giornaliera (pezzi/giorno) su una o più fasi/prodotti.
"""

from __future__ import annotations

import math
import random
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Mapping, Optional, Tuple


# =============================================================================
# Enumerazioni e costanti
# =============================================================================

class Scenario(str, Enum):
    """Scenario che altera esclusivamente i tempi tramite fattori casuali."""
    BASE = "base"
    CRITICO = "critico"
    OTTIMIZZATO = "ottimizzato"


class Fase(str, Enum):
    """Fasi del processo; la presenza effettiva dipende dal prodotto (vedi FASI_PRODOTTO)."""
    TAGLIO = "Taglio"
    CUCITURA = "Cucitura"
    STAMPA = "Stampa"
    RICAMO = "Ricamo"
    FINITURA = "Finitura"
    CONFEZIONAMENTO = "Confezionamento"


# Prodotti simulati
PRODOTTI: Tuple[str, ...] = (
    "T-shirt",
    "Polo",
    "Felpa con cappuccio",
    "Pantaloni sportivi",
    "Camicia",
    "Giacca leggera",
)

# fasi per prodotto
FASI_PRODOTTO: Mapping[str, Tuple[Fase, ...]] = {
    "T-shirt": (Fase.TAGLIO, Fase.CUCITURA, Fase.STAMPA, Fase.FINITURA),
    "Polo": (Fase.TAGLIO, Fase.CUCITURA, Fase.STAMPA, Fase.FINITURA),
    "Felpa con cappuccio": (Fase.TAGLIO, Fase.CUCITURA, Fase.STAMPA, Fase.FINITURA),
    "Pantaloni sportivi": (Fase.TAGLIO, Fase.CUCITURA, Fase.RICAMO, Fase.FINITURA),
    "Camicia": (Fase.TAGLIO, Fase.CUCITURA, Fase.RICAMO, Fase.FINITURA, Fase.CONFEZIONAMENTO),
    "Giacca leggera": (Fase.TAGLIO, Fase.CUCITURA, Fase.RICAMO, Fase.FINITURA, Fase.CONFEZIONAMENTO),
}

# Taglie ammesse
TAGLIE: Tuple[str, ...] = ("S", "M", "L", "XL", "XXL")


# =============================================================================
# Strutture dati
# =============================================================================

@dataclass(frozen=True)
class FattoriTaglia:
    """
    Fattori correttivi per taglia:
    - fattore_consumo: moltiplica il consumo base (m/capo) del tessuto.
    - scarto_aggiuntivo: incremento assoluto dello scarto (es. 0.01 = +1 p.p.).
    - fattore_tempo: moltiplica i tempi di tutte le fasi (h/pezzo).
    """
    fattore_consumo: float
    scarto_aggiuntivo: float
    fattore_tempo: float


FATTORI_TAGLIA: Mapping[str, FattoriTaglia] = {
    "S":   FattoriTaglia(0.95, 0.000, 0.98),
    "M":   FattoriTaglia(1.00, 0.000, 1.00),
    "L":   FattoriTaglia(1.05, 0.005, 1.02),
    "XL":  FattoriTaglia(1.10, 0.010, 1.04),
    "XXL": FattoriTaglia(1.20, 0.020, 1.05),
}


@dataclass
class ParametriFase:
    """
    Parametri BASE di una fase
        il TEMPO potrà essere influenzato dallo scenario:
    - tempo_unitario_h: ore per realizzare 1 pezzo in questa fase (valore BASE).
    - capacita_giornaliera: capacità della fase (pezzi/giorno).
    """
    tempo_unitario_h: float
    capacita_giornaliera: int


@dataclass
class ParametriTessuto:
    """
    Parametri BASE del tessuto per prodotto:
    - stock_m: metri a magazzino disponibili.
    - consumo_base_m: metri/capo (prima dei fattori taglia e scarto).
    - scarto_base: scarto medio (0.05 = 5%).
    - tempo_per_metro_base_h: ore per produrre 1 metro di tessuto (BASE).
    - capacita_m_giorno: capacità di produzione del tessuto (m/giorno).
    - prezzo_metro_euro: costo €/m del tessuto.
    """
    stock_m: float
    consumo_base_m: float
    scarto_base: float
    tempo_per_metro_base_h: float
    capacita_m_giorno: int
    prezzo_metro_euro: float


@dataclass(frozen=True)
class SpecificaScenario:
    """Distribuzione del fattore moltiplicativo dei TEMPI (Gauss tagliata su [minimo, massimo])."""
    media: float
    sigma: float
    minimo: float
    massimo: float


SPEC_SCENARIO: Mapping[Scenario, SpecificaScenario] = {
    Scenario.BASE:        SpecificaScenario(1.00, 0.06, 0.85, 1.20),
    Scenario.CRITICO:     SpecificaScenario(1.25, 0.15, 1.00, 1.70),
    Scenario.OTTIMIZZATO: SpecificaScenario(0.90, 0.05, 0.80, 1.05),
}


@dataclass
class EsitoFase:
    """Risultato per fase: tempo (h), giorni e costo (€)."""
    tempo_h: float
    giorni: int
    costo_euro: float


@dataclass
class EsitoProdotto:
    """Risultati per prodotto: tessuto + fasi + aggregati."""
    tempo_tessuto_h: float
    giorni_tessuto: int
    costo_tessuto_euro: float
    fasi: Dict[Fase, EsitoFase]
    tempo_totale_h: float
    giorni_prodotto: int
    costo_totale_euro: float


@dataclass
class EsitoSimulazione:
    """Risultati complessivi del lotto."""
    tempo_totale_h: float
    giorni_collobott: int
    costo_totale_euro: float
    per_prodotto: Dict[str, EsitoProdotto]


# =============================================================================
# Utility
# =============================================================================

def _rng(seed: Optional[int] = None) -> random.Random:
    #impostare seed fisso per risultati da confrontare/testare
    return random.Random(seed)


def _clamp(x: float, lo: float, hi: float) -> float:
    """Limita x nell'intervallo [lo, hi]."""
    return max(lo, min(hi, x))


def _ore(x: float) -> str:
    """Formato ore a 2 decimali per stampa compatta."""
    return f"{x:.2f}"


# =============================================================================
# Generazione INPUT BASE (indipendenti dallo scenario)
# =============================================================================

def genera_quantita_totali(rng: random.Random, q_min: int = 50, q_max: int = 300) -> Dict[str, int]:
    """
    Genera le quantità totali per prodotto come interi casuali in [q_min, q_max].
    """
    if q_min <= 0 or q_max <= 0 or q_min > q_max:
        raise ValueError("Parametri q_min/q_max non validi.")
    return {p: rng.randint(q_min, q_max) for p in PRODOTTI}


def distribuisci_quantita_taglie_domandata(rng: random.Random, q_tot: int) -> Dict[str, int]:
    """
    Ripartisce q_tot per taglia usando pesi di domanda realistici (XXL meno richiesta).
    Pesi base: S=0.15, M=0.35, L=0.30, XL=0.15, XXL=0.05 (±10% di variazione).
    Garantisce che la somma per taglia torni esattamente a q_tot.
    """
    if q_tot <= 0:
        return {t: 0 for t in TAGLIE}

    pesi_base = {"S": 0.15, "M": 0.35, "L": 0.30, "XL": 0.15, "XXL": 0.05}
    pesi = {t: max(1e-6, w * rng.uniform(0.9, 1.1)) for t, w in pesi_base.items()}
    s = sum(pesi.values())
    quote = {t: w / s for t, w in pesi.items()}

    alloc = {t: int(q_tot * q) for t, q in quote.items()}
    residuo = q_tot - sum(alloc.values())

    # Assegna residuo partendo dalle taglie più richieste (quote più alte)
    for t in sorted(quote, key=quote.get, reverse=True)[:residuo]:
        alloc[t] += 1
    return alloc


def genera_quantita_per_taglia(
    rng: random.Random, quantita_totali: Mapping[str, int]
) -> Dict[str, Dict[str, int]]:
    """Applica la ripartizione per taglia a ciascun prodotto."""
    return {p: distribuisci_quantita_taglie_domandata(rng, q) for p, q in quantita_totali.items()}


def genera_parametri_fasi_base(rng: random.Random) -> Dict[str, Dict[Fase, ParametriFase]]:
    """
    Genera parametri BASE delle fasi (tempo unitario e capacità) per ciascun prodotto.
    NOTA: i tempi saranno poi perturbati dallo scenario; capacità restano fisse.
    """
    parametri: Dict[str, Dict[Fase, ParametriFase]] = {}
    for prodotto in PRODOTTI:
        parametri[prodotto] = {}
        for fase in FASI_PRODOTTO[prodotto]:
            if fase is Fase.TAGLIO:
                tempo = rng.uniform(0.05, 0.15); cap = rng.randint(900, 1500)
            elif fase is Fase.CUCITURA:
                tempo = rng.uniform(0.10, 1.50); cap = rng.randint(200, 800)
            elif fase is Fase.RICAMO:
                tempo = rng.uniform(0.05, 0.30); cap = rng.randint(400, 1000)
            elif fase is Fase.STAMPA:
                tempo = rng.uniform(0.02, 0.10); cap = rng.randint(600, 2000)
            elif fase is Fase.FINITURA:
                tempo = rng.uniform(0.05, 0.10); cap = rng.randint(1000, 2000)
            elif fase is Fase.CONFEZIONAMENTO:
                tempo = rng.uniform(0.02, 0.08); cap = rng.randint(1500, 2500)
            else:
                raise ValueError(f"Fase non gestita: {fase}")
            parametri[prodotto][fase] = ParametriFase(tempo_unitario_h=tempo, capacita_giornaliera=cap)
    return parametri


def genera_parametri_tessuto_base(rng: random.Random) -> Dict[str, ParametriTessuto]:
    """
    Genera parametri BASE del tessuto per ogni prodotto:
    - scarto/stock/capacità/prezzo fissi tra scenari
    - tempo_per_metro_base_h sarà perturbato dallo scenario
    """
    parametri: Dict[str, ParametriTessuto] = {}
    for prodotto in PRODOTTI:
        if prodotto in ("T-shirt", "Polo"):
            consumo_base = rng.uniform(0.9, 1.2); prezzo_m = rng.uniform(3.0, 6.0)
        elif prodotto in ("Pantaloni sportivi", "Camicia"):
            consumo_base = rng.uniform(1.4, 1.9); prezzo_m = rng.uniform(5.0, 9.0)
        else:  # Felpa, Giacca
            consumo_base = rng.uniform(1.8, 2.6); prezzo_m = rng.uniform(7.0, 12.0)

        scarto_base = rng.uniform(0.04, 0.08)            # 4–8%
        stock_m = rng.randint(800, 2500)                 # metri a magazzino
        tempo_per_metro = rng.uniform(0.006, 0.018)      # h/m (≈ 21s–65s)
        capacita_m_giorno = rng.randint(3500, 9000)      # m/giorno

        parametri[prodotto] = ParametriTessuto(
            stock_m=stock_m,
            consumo_base_m=consumo_base,
            scarto_base=scarto_base,
            tempo_per_metro_base_h=tempo_per_metro,
            capacita_m_giorno=capacita_m_giorno,
            prezzo_metro_euro=prezzo_m,
        )
    return parametri


def genera_costi_orari_fasi(rng: random.Random) -> Dict[Fase, float]:
    """
    Definisce i costi orari (€/h) delle fasi/reparti.
    Sostituisci i range con dati reali se disponibili.
    """
    return {
        Fase.TAGLIO: rng.uniform(22.0, 30.0),
        Fase.CUCITURA: rng.uniform(20.0, 28.0),
        Fase.STAMPA: rng.uniform(18.0, 26.0),
        Fase.RICAMO: rng.uniform(19.0, 27.0),
        Fase.FINITURA: rng.uniform(16.0, 22.0),
        Fase.CONFEZIONAMENTO: rng.uniform(15.0, 21.0),
    }


def genera_costo_orario_tessitura(rng: random.Random) -> float:
    """Costo orario (€/h) del reparto produzione tessuto."""
    return rng.uniform(25.0, 35.0)


# =============================================================================
# Scenari: applicazione dei soli fattori sui TEMPI
# =============================================================================

def applica_scenario_tempi(
    rng: random.Random,
    parametri_fasi_base: Mapping[str, Mapping[Fase, ParametriFase]],
    parametri_tessuto_base: Mapping[str, ParametriTessuto],
    scenario: Scenario,
) -> Tuple[Dict[str, Dict[Fase, ParametriFase]], Dict[str, ParametriTessuto]]:
    """
    Applica lo scenario selezionato SOLO ai TEMPI, restituendo copie dei parametri.
    - Fasi: tempo_unitario_h *= fattore scenario
    - Tessuto: tempo_per_metro_base_h *= fattore scenario
    Scarto, stock, capacità e prezzi NON vengono modificati.
    """
    spec = SPEC_SCENARIO[scenario]
    pf = deepcopy(parametri_fasi_base)
    pt = deepcopy(parametri_tessuto_base)

    for prodotto in PRODOTTI:
        # Tempo per metro tessuto
        fattore_tess = _clamp(rng.gauss(spec.media, spec.sigma), spec.minimo, spec.massimo)
        pt[prodotto].tempo_per_metro_base_h *= fattore_tess

        # Tempi di fase
        # Prima usavo gauss “puro”, ma in rari casi sforava troppo → clamp per evitare tempi irrealistici.
        for fase, p in pf[prodotto].items():
            fattore = _clamp(rng.gauss(spec.media, spec.sigma), spec.minimo, spec.massimo)
            p.tempo_unitario_h *= fattore

    return pf, pt


# =============================================================================
# Simulazione del lotto: calcolo tempi/giorni/costi
# =============================================================================

def simula_lotto(
    quantita_per_taglia: Mapping[str, Mapping[str, int]],
    parametri_fasi: Mapping[str, Mapping[Fase, ParametriFase]],
    parametri_tessuto: Mapping[str, ParametriTessuto],
    costi_orari_fasi: Mapping[Fase, float],
    costo_orario_tessitura: float,
    verbose: bool = True,
) -> EsitoSimulazione:
    """
    Simula l'intero lotto e calcola:
    - TEMPI (ore) e GIORNI per prodotto/fase + tessuto.
    - COSTI: tessuto (€/m * fabbisogno), tessitura (€/h * ore tessuto), fasi (€/h * ore fase).
    - AGGREGATI: tempo totale, giorni (collo di bottiglia), costo totale.
    """
    tempo_totale_h = 0.0
    giorni_collobott = 0
    costo_totale_euro = 0.0
    per_prodotto: Dict[str, EsitoProdotto] = {}

    if verbose:
        print("\n=== SIMULAZIONE LOTTO (tempi, giorni, costi) ===")

    for prodotto in PRODOTTI:
        dist_taglie = quantita_per_taglia[prodotto]
        q_tot = sum(dist_taglie.values())
        tess = parametri_tessuto[prodotto]

        # ---------- Tessuto: fabbisogno, costo materiale, eventuale produzione interna ----------
        fabbisogno_m = 0.0
        for taglia, q in dist_taglie.items():
            if q <= 0:
                continue
            ft = FATTORI_TAGLIA[taglia]
            scarto_eff = tess.scarto_base + ft.scarto_aggiuntivo
            consumo_eff = tess.consumo_base_m * ft.fattore_consumo * (1.0 + scarto_eff)
            fabbisogno_m += q * consumo_eff

        costo_materiale_euro = fabbisogno_m * tess.prezzo_metro_euro

        metri_da_produrre = max(0.0, fabbisogno_m - tess.stock_m)
        tempo_tessuto_h = metri_da_produrre * tess.tempo_per_metro_base_h
        giorni_tessuto = math.ceil(metri_da_produrre / tess.capacita_m_giorno) if metri_da_produrre > 0 else 0
        costo_tessitura_euro = tempo_tessuto_h * costo_orario_tessitura

        tempo_prodotto_h = tempo_tessuto_h
        giorni_prodotto = giorni_tessuto
        costo_prodotto_euro = costo_materiale_euro + costo_tessitura_euro

        # ---------- Fasi a valle (solo quelle previste per il prodotto) ----------
        esiti_fasi: Dict[Fase, EsitoFase] = {}
        for fase in FASI_PRODOTTO[prodotto]:
            pf = parametri_fasi[prodotto][fase]

            # tempo fase = somma sulle taglie: q_t * (tempo_unitario_h * fattore_tempo_taglia)
            tempo_fase_h = 0.0
            for taglia, q in dist_taglie.items():
                if q <= 0:
                    continue
                ft = FATTORI_TAGLIA[taglia]
                tempo_fase_h += q * (pf.tempo_unitario_h * ft.fattore_tempo)

            giorni_fase = math.ceil(q_tot / pf.capacita_giornaliera)
            costo_fase_eur = tempo_fase_h * costi_orari_fasi[fase]

            esiti_fasi[fase] = EsitoFase(tempo_h=tempo_fase_h, giorni=giorni_fase, costo_euro=costo_fase_eur)

            tempo_prodotto_h += tempo_fase_h
            costo_prodotto_euro += costo_fase_eur
            giorni_prodotto = max(giorni_prodotto, giorni_fase)

        per_prodotto[prodotto] = EsitoProdotto(
            tempo_tessuto_h=tempo_tessuto_h,
            giorni_tessuto=giorni_tessuto,
            costo_tessuto_euro=costo_materiale_euro + costo_tessitura_euro,
            fasi=esiti_fasi,
            tempo_totale_h=tempo_prodotto_h,
            giorni_prodotto=giorni_prodotto,
            costo_totale_euro=costo_prodotto_euro,
        )

        tempo_totale_h += tempo_prodotto_h
        costo_totale_euro += costo_prodotto_euro
        giorni_collobott = max(giorni_collobott, giorni_prodotto)

        if verbose:
            print(f"\n>> {prodotto}: {q_tot} pz")
            print(f"   Tessuto: fabbisogno={fabbisogno_m:.1f} m, stock={tess.stock_m:.1f} m, "
                  f"da produrre={metri_da_produrre:.1f} m → { _ore(tempo_tessuto_h) } h (≈ {giorni_tessuto} gg)")
            print(f"   Costo materiale: € {costo_materiale_euro:.2f} | Costo tessitura: € {costo_tessitura_euro:.2f}")
            for fase, esito in esiti_fasi.items():
                print(f"   - {fase.value}: { _ore(esito.tempo_h) } h, {esito.giorni} gg, costo € {esito.costo_euro:.2f}")
            print(f"   Totale prodotto: { _ore(tempo_prodotto_h) } h | {giorni_prodotto} gg | € {costo_prodotto_euro:.2f}")

    if verbose:
        print("\n=== RISULTATO COMPLESSIVO ===")
        print(f"Tempo totale lotto: { _ore(tempo_totale_h) } h")
        print(f"Giorni totali (collo di bottiglia): {giorni_collobott}")
        print(f"Costo totale lotto: € {costo_totale_euro:.2f}")

    return EsitoSimulazione(
        tempo_totale_h=tempo_totale_h,
        giorni_collobott=giorni_collobott,
        costo_totale_euro=costo_totale_euro,
        per_prodotto=per_prodotto,
    )


# =============================================================================
# KPI: utilizzo reparti e collo di bottiglia
# =============================================================================

def calcola_kpi_utilizzo(
    quantita_per_taglia: Mapping[str, Mapping[str, int]],
    parametri_fasi: Mapping[str, Mapping[Fase, ParametriFase]],
    esito: EsitoSimulazione,
) -> Dict[str, Dict[Fase, float]]:
    """
    KPI di UTILIZZO per fase/prodotto: misura quanto una fase è al limite.
    Definizione: utilizzo = giorni_fase / giorni_collobott ∈ [0, 1]
    - giorni_fase = ceil(q_tot_prodotto / capacità_giornaliera_fase)
    - giorni_collobott = massimo giorni su tutte le fasi/prodotti
    Valori vicini a 1.0 indicano fasi critiche (collo potenziale).
    """
    kpi: Dict[str, Dict[Fase, float]] = {}
    g_cbott = max(1, esito.giorni_collobott)

    for prodotto, dist_taglie in quantita_per_taglia.items():
        q_tot = sum(dist_taglie.values())
        kpi[prodotto] = {}
        for fase, p in parametri_fasi[prodotto].items():
            giorni_fase = math.ceil(q_tot / p.capacita_giornaliera)
            kpi[prodotto][fase] = min(1.0, giorni_fase / g_cbott)
    return kpi


def identifica_collo_di_bottiglia(
    kpi_utilizzo: Mapping[str, Mapping[Fase, float]]
) -> Tuple[str, Fase, float]:
    """
    Restituisce (prodotto, fase, utilizzo) con il valore di utilizzo più alto.
    """
    best_prod, best_fase, best_u = None, None, -1.0
    for prodotto, mf in kpi_utilizzo.items():
        for fase, u in mf.items():
            if u > best_u:
                best_prod, best_fase, best_u = prodotto, fase, u
    assert best_prod is not None
    return best_prod, best_fase, best_u


def stampa_cruscotto_kpi(kpi_utilizzo: Mapping[str, Mapping[Fase, float]], top_n: int = 10) -> None:
    """
    Stampa un cruscotto sintetico ordinato per utilizzo decrescente (prime top_n voci).
    """
    righe = []
    for prodotto, mf in kpi_utilizzo.items():
        for fase, u in mf.items():
            righe.append((u, prodotto, fase))
    righe.sort(reverse=True, key=lambda x: x[0])

    print("\n=== KPI Utilizzo (prime voci) ===")
    for i, (u, prod, fase) in enumerate(righe[:top_n], start=1):
        print(f"{i:>2}. {prod:20s} | {fase.value:16s} | utilizzo={u:0.2f}")


# =============================================================================
# Analisi WHAT-IF: variazione della capacità giornaliera
# =============================================================================

def analisi_what_if_capacita(
    rng: random.Random,
    quantita_per_taglia: Mapping[str, Mapping[str, int]],
    parametri_fasi_base: Mapping[str, Mapping[Fase, ParametriFase]],
    parametri_tessuto_base: Mapping[str, ParametriTessuto],
    costi_orari_fasi: Mapping[Fase, float],
    costo_orario_tessitura: float,
    scenario: Scenario,
    prodotto_target: Optional[str],
    fase_target: Optional[Fase],
    moltiplicatori_capacita: Tuple[float, ...] = (0.8, 1.0, 1.1, 1.2, 1.3, 1.5),
    verbose: bool = False,
) -> Dict[float, EsitoSimulazione]:
    """
    Esegue un'analisi what-if variando la CAPACITÀ giornaliera (pezzi/giorno).

    Modalità:
    - prodotto_target=None e fase_target=None → scala TUTTE le fasi di TUTTI i prodotti.
    - solo prodotto_target → scala tutte le fasi di quel prodotto.
    - solo fase_target → scala quella fase per tutti i prodotti che la possiedono.
    - entrambi → scala SOLO quella fase di quel prodotto.

    Per ciascun moltiplicatore m: cap' = round(cap * m) (min 1), poi simula.
    """
    # Applica scenario ai TEMPI (poi modificheremo solo le capacità)
    pf_scen, pt_scen = applica_scenario_tempi(rng, parametri_fasi_base, parametri_tessuto_base, scenario)

    risultati: Dict[float, EsitoSimulazione] = {}
    for m in moltiplicatori_capacita:
        pf_mod = {
            p: {f: ParametriFase(pp.tempo_unitario_h, pp.capacita_giornaliera)
                for f, pp in mp.items()}
            for p, mp in pf_scen.items()
        }

        def _scala_cap(p: str, f: Fase) -> None:
            cap0 = pf_mod[p][f].capacita_giornaliera
            cap1 = max(1, int(round(cap0 * m)))
            pf_mod[p][f].capacita_giornaliera = cap1

        if prodotto_target is None and fase_target is None:
            for p in PRODOTTI:
                for f in FASI_PRODOTTO[p]:
                    _scala_cap(p, f)
        elif prodotto_target is not None and fase_target is None:
            for f in FASI_PRODOTTO[prodotto_target]:
                _scala_cap(prodotto_target, f)
        elif prodotto_target is None and fase_target is not None:
            for p in PRODOTTI:
                if fase_target in FASI_PRODOTTO[p]:
                    _scala_cap(p, fase_target)
        else:
            _scala_cap(prodotto_target, fase_target)

        esito = simula_lotto(
            quantita_per_taglia=quantita_per_taglia,
            parametri_fasi=pf_mod,
            parametri_tessuto=pt_scen,
            costi_orari_fasi=costi_orari_fasi,
            costo_orario_tessitura=costo_orario_tessitura,
            verbose=verbose,
        )
        risultati[m] = esito

    return risultati


def stampa_confronto_what_if(baseline: EsitoSimulazione, risultati: Mapping[float, EsitoSimulazione]) -> None:
    """
    Confronto sintetico tra baseline (m=1.0) e scenari what-if (altri moltiplicatori).
    Stampa: giorni totali, ore totali, costo totale e delta rispetto alla baseline.
    """
    base_g = baseline.giorni_collobott
    base_t = baseline.tempo_totale_h
    base_c = baseline.costo_totale_euro

    righe = []
    for m, esito in risultati.items():
        dg = base_g - esito.giorni_collobott
        dt = base_t - esito.tempo_totale_h
        dc = base_c - esito.costo_totale_euro
        righe.append((m, esito.giorni_collobott, esito.tempo_totale_h, esito.costo_totale_euro, dg, dt, dc))

    righe.sort(key=lambda r: (r[1], -r[2]))  # preferisci meno giorni, poi meno ore

    print("\n=== WHAT-IF Capacità: confronto con baseline ===")
    print("  m   | giorni |   ore   |   costo €   |  deltagiorni |  deltaore  |  deltacosto €")
    print("------+--------+---------+-------------+----------+--------+-----------")
    for m, g, t, c, dg, dt, dc in righe:
        print(f"{m:>5.2f}| {g:>6d} | {t:>7.2f} | {c:>11.2f} | {dg:>8.0f} | {dt:>6.2f} | {dc:>9.2f}")


# =============================================================================
# Esempio/dimostrazione locale (facoltativo)
# =============================================================================

def esempio_completo(seed: Optional[int] = 42) -> None:
    """
    Demo rapida:
      1) Simulazione dei 3 scenari sullo stesso lotto.
      2) KPI sullo scenario BASE.
      3) What-if di capacità sulla fase/prodotto più al limite.
    """
    rng = _rng(seed)

    # Lotto fisso
    q_tot = genera_quantita_totali(rng, q_min=80, q_max=220)
    q_taglie = genera_quantita_per_taglia(rng, q_tot)

    # Parametri BASE e costi
    pf_base = genera_parametri_fasi_base(rng)
    pt_base = genera_parametri_tessuto_base(rng)
    costi_fasi = genera_costi_orari_fasi(rng)
    costo_tess = genera_costo_orario_tessitura(rng)

    # 1) Tre scenari
    for scenario in (Scenario.BASE, Scenario.CRITICO, Scenario.OTTIMIZZATO):
        print("\n" + "=" * 76)
        print(f"SCENARIO: {scenario.value.upper()}")
        print("=" * 76)
        pf_s, pt_s = applica_scenario_tempi(rng, pf_base, pt_base, scenario)
        _ = simula_lotto(q_taglie, pf_s, pt_s, costi_fasi, costo_tess, verbose=True)

    # 2) KPI sul BASE
    print("\n" + "=" * 76)
    print("KPI E COLLO DI BOTTIGLIA (Scenario BASE)")
    print("=" * 76)
    pf_s, pt_s = applica_scenario_tempi(rng, pf_base, pt_base, Scenario.BASE)
    esito_base = simula_lotto(q_taglie, pf_s, pt_s, costi_fasi, costo_tess, verbose=False)
    kpi = calcola_kpi_utilizzo(q_taglie, pf_s, esito_base)
    stampa_cruscotto_kpi(kpi, top_n=10)
    prod_cbott, fase_cbott, u = identifica_collo_di_bottiglia(kpi)
    print(f"\nCollo di bottiglia: {prod_cbott} – {fase_cbott.value} (utilizzo={u:0.2f})")

    # 3) What-if sulla fase più critica
    risultati = analisi_what_if_capacita(
        rng=rng,
        quantita_per_taglia=q_taglie,
        parametri_fasi_base=pf_base,
        parametri_tessuto_base=pt_base,
        costi_orari_fasi=costi_fasi,
        costo_orario_tessitura=costo_tess,
        scenario=Scenario.BASE,
        prodotto_target=prod_cbott,
        fase_target=fase_cbott,
        moltiplicatori_capacita=(1.0, 1.1, 1.2, 1.3, 1.5),
        verbose=False,
    )
    stampa_confronto_what_if(esito_base, risultati)


if __name__ == "__main__":
    # Esegui la demo se lanci direttamente questo file
    esempio_completo(seed=42)
