# blend-passport

**Scopri quale codice c'è in un file `.blend` prima di aprirlo.**

[English](README.md)

Un `.blend` può contenere codice Python che parte quando lo apri. Nel 2025
[modelli 3D gratuiti su CGTrader](https://www.kaspersky.com/blog/malicious-blender-model-files/54948/)
sono stati usati così per diffondere un malware che ruba password.

blend-passport legge il file come semplici byte e spiega in parole semplici
quale codice contiene, quando partirebbe e cosa farebbe. Non ha bisogno di
Blender, non esegue mai il codice e non invia nulla in rete.

## Uso

Scarica questo repository, fai doppio clic su `BlendPassport.pyw` e scegli i
file. Oppure da terminale:

```
python -m pip install zstandard
python -m blend_passport modello.blend
python -m blend_passport cartella/ --html rapporto.html --lang it
```

Serve Python 3.12 o successivo. `zstandard` legge i file salvati con l'opzione
"Compress" di Blender; senza, risultano "non letti", mai puliti.

## Provato sui trucchi di una campagna reale

Nel 2025 un malware è stato nascosto in uno script di Rigify, `Rig_Ui.py`.
Abbiamo ricostruito i trucchi descritti da
[Morphisec](https://www.morphisec.com/blog/morphisec-thwarts-russian-linked-stealc-v2-campaign-targeting-blender-users-via-malicious-blend-files/)
e dagli [utenti di Blender Artists](https://blenderartists.org/t/blend-files-can-execute-malware/1591331)
in file che non fanno nulla.

In quei file blend-passport dà "attenzione alta", segnala solo le righe aggiunte
al vero script di 2000 righe e rivela l'indirizzo web mascherato. Se sono
nascosti solo pezzi di indirizzo non può mostrarlo: dice che c'è qualcosa che
non riesce a ricostruire. Sono ricostruzioni nostre da rapporti pubblici, **non
il malware vero**.

## Limiti

- **Non è un antivirus e non può dimostrare che un file sia sicuro.** Chi
  studia le regole può trovare un trucco che non conosce.
- È provato su campioni innocui e ricostruzioni, non ancora su malware reale.
- Non cerca file costruiti per sfruttare errori di Blender stesso.
- Non controlla gli add-on `.zip`, gli shader OSL e i file collegati.
- I formati precedenti alla 5.3 sono provati solo con file costruiti a mano.

Tieni disattivato "Auto Run Python Scripts" nelle preferenze di Blender,
qualunque cosa dica il rapporto.

L'elenco completo di ciò che trova è nel [README inglese](README.md).
Licenza: [GPL-3.0-or-later](LICENSE).
