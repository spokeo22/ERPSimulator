Note di esecuzione: 
In coda al file runner.py ho riportato una tabella riassuntiva con i parametri accettati in ingresso dal simulatore (vedere repository). 

Esecuzione su ambiente con pyton già installato: 

Es: python runner.py --scenario all --kpi --seed (Get-Random) 

 

Alternativa: Allo scopo di rendere più agevole e standard l’esecuzione del simulatore, ho ritenuto utile fornire anche una soluzione di esecuzione tramite file Dockerfile contenente i comandi necessari ad eseguire una macchina Podman: 

Dopo l’installazione di Podman, eseguire i seguenti comandi: 

#Per effettuare la build dell’immagine: 

podman build -t simulatore-produzione:latest -f Dockerfile . 

 
#Per eseguire la macchina ed eseguire gli script 

podman run --rm -it   -v "$(Get-Location):/app:z"   -w /app   simulatore-produzione:latest   --scenario all --kpi   --seed (Get-Random) 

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