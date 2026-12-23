# SPDX-License-Identifier: GPL-3.0-or-later
"""Every sentence shown to people, in every language. Code only uses the keys."""
import locale
from typing import NamedTuple

LANGUAGES = ("en", "it")


class Message(NamedTuple):
    key: str
    values: tuple = ()


TEXTS = {
    # Levels: title and advice
    "high": {"en": "HIGH ATTENTION", "it": "ATTENZIONE ALTA"},
    "medium": {"en": "MEDIUM ATTENTION", "it": "ATTENZIONE MEDIA"},
    "low": {"en": "LOW ATTENTION", "it": "ATTENZIONE BASSA"},
    "none": {"en": "NO CODE FOUND", "it": "NESSUN CODICE TROVATO"},
    "incomplete": {"en": "INCOMPLETE CHECK", "it": "ANALISI INCOMPLETA"},
    "unreadable": {"en": "NOT READ", "it": "NON LETTO"},
    "high_advice": {"en": "Do not open it until someone has checked it.",
                    "it": "Non aprirlo senza averlo fatto controllare."},
    "medium_advice": {"en": "It has code that deserves a look before you trust it.",
                      "it": "Contiene codice che merita uno sguardo prima di fidarsi."},
    "low_advice": {"en": "It has code or links, but nothing sensitive that I can recognize.",
                   "it": "Contiene codice o collegamenti, ma niente di delicato tra ciò che so riconoscere."},
    "none_advice": {"en": "I found no scripts, complex drivers or hidden files.",
                    "it": "Non ho trovato script, driver complessi o file nascosti."},
    "incomplete_advice": {"en": "I could not read everything: do not treat it as clean.",
                          "it": "Non ho potuto leggere tutto: non considerarlo pulito."},
    "unreadable_advice": {"en": "The file was not checked.", "it": "Il file non è stato analizzato."},
    "high_short": {"en": "high", "it": "alta"},
    "medium_short": {"en": "medium", "it": "media"},
    "low_short": {"en": "low", "it": "bassa"},

    # What the code does
    "network": {"en": "connects to the internet", "it": "si collega a internet"},
    "programs": {"en": "starts other programs on the computer", "it": "avvia altri programmi sul computer"},
    "files": {"en": "writes, moves or deletes files", "it": "scrive, sposta o cancella file"},
    "dynamic": {"en": "runs code that is built on the spot", "it": "esegue codice costruito al momento"},
    "encoded": {"en": "has encoded parts that people cannot read",
                "it": "contiene parti codificate, non leggibili a occhio"},
    "unknown": {"en": "does something that I could not work out: a person should check it",
                "it": "fa qualcosa che non riesco a ricostruire: va controllato a mano"},
    "startup": {"en": "can make itself start with the computer", "it": "può farsi riavviare insieme al computer"},
    "secrets": {"en": "looks for passwords, keys or other personal data",
                "it": "cerca password, chiavi o altri dati personali"},
    "persistent": {"en": "stays active or changes Blender's settings",
                   "it": "resta attivo o cambia le impostazioni di Blender"},
    "line": {"en": "line {0}: {1}", "it": "riga {0}: {1}"},
    "line_hidden": {"en": "line {0}: {1}, in hidden code", "it": "riga {0}: {1}, in codice nascosto"},
    "address": {"en": "web address: {0}", "it": "indirizzo web: {0}"},
    "external_text": {"en": "its content is in an external file that was not checked: {0}",
                      "it": "il contenuto sta in un file esterno, non controllato: {0}"},
    "not_understood": {"en": "partly unreadable for me: a person should check it",
                       "it": "in parte illeggibile per me: va controllato a mano"},
    "programs_found": {"en": "executable files found: {0}", "it": "file eseguibili trovati: {0}"},

    # What was found, and when it starts
    "script": {"en": "Script “{0}”", "it": "Script «{0}»"},
    "driver": {"en": "Driver with Python code", "it": "Driver con codice Python"},
    "program": {"en": "Program hidden in the data", "it": "Programma nascosto tra i dati"},
    "library": {"en": "Link to another file: {0}", "it": "Collegamento a un altro file: {0}"},
    "on_open": {"en": "Starts on its own when the file is opened, if auto-run is on or you allow it.",
                "it": "Parte da solo all'apertura, se gli script automatici sono attivi o li consenti."},
    "on_freestyle": {"en": "Starts during a Freestyle render.", "it": "Parte durante il rendering Freestyle."},
    "on_demand": {"en": "Does not start on its own: a person or other code must run it.",
                  "it": "Non parte da solo: serve che qualcuno o altro codice lo avvii."},
    "on_inner_open": {"en": "It is in another .blend hidden inside this file. It normally does not start with the "
                            "outer file, but it can if the inner one is extracted and opened.",
                      "it": "È in un altro .blend nascosto dentro questo file. Di norma non parte aprendo il file "
                            "esterno, ma può partire se quello interno viene estratto e aperto."},
    "on_update": {"en": "Is calculated automatically when the scene updates.",
                  "it": "Viene calcolato da solo quando la scena si aggiorna."},
    "not_expected": {"en": "A 3D model does not need one.", "it": "Un modello 3D non ne ha bisogno."},
    "on_link": {"en": "Blender loads that file too: check it separately.",
                "it": "Blender carica anche quello: controllalo a parte."},

    # What could not be read
    "zstd_missing": {"en": "The file is compressed (zstd) and the module that reads it is missing. "
                           "Install it with: python -m pip install zstandard",
                     "it": "Il file è compresso (zstd) e manca il modulo per leggerlo. "
                           "Installalo con: python -m pip install zstandard"},
    "bad_compression": {"en": "Damaged compression: {0}", "it": "Compressione danneggiata: {0}"},
    "too_big": {"en": "The file is too big once decompressed.",
                "it": "Il file, una volta decompresso, è troppo grande."},
    "unknown_format": {"en": "This is a Blender file, but in a format that I do not know yet.",
                       "it": "È un file Blender, ma in un formato che non conosco ancora."},
    "not_blend": {"en": "This is not a .blend file.", "it": "Non è un file .blend."},
    "cannot_open": {"en": "I cannot open the file: {0}.", "it": "Non riesco ad aprire il file: {0}."},
    "truncated": {"en": "The file is truncated or damaged: part of it cannot be read.",
                  "it": "Il file è troncato o danneggiato: una parte non è leggibile."},
    "no_schema": {"en": "The file's internal map is missing: I cannot look for code.",
                  "it": "Manca la mappa interna del file: non posso cercare il codice."},
    "bad_element": {"en": "One element of the file is damaged and was not read ({0}).",
                    "it": "Un elemento del file è danneggiato e non è stato letto ({0})."},
    "script_lines_odd": {"en": "Script “{0}” has lines that are linked in an odd way.",
                         "it": "Lo script «{0}» ha righe collegate in modo anomalo."},
    "script_line_missing": {"en": "Script “{0}” is missing the text of a line.",
                            "it": "Nello script «{0}» manca il testo di una riga."},
    "too_nested": {"en": "There are too many files inside one another: I did not read them all.",
                   "it": "Ci sono troppi file uno dentro l'altro: non li ho letti tutti."},
    "inner_unreadable": {"en": "There is an inner file that I cannot read. {0}",
                         "it": "C'è un file interno che non riesco a leggere. {0}"},
    "inner_problem": {"en": "Inner file: {0}", "it": "File interno: {0}"},

    # Page, command and window
    "page_title": {"en": "Blender file passport", "it": "Passaporto dei file Blender"},
    "saved_with": {"en": "Saved with Blender {0}", "it": "Salvato con Blender {0}"},
    "see_code": {"en": "See the code", "it": "Vedi il codice"},
    "problems_title": {"en": "What I could not read", "it": "Cosa non ho potuto leggere"},
    "disclaimer": {"en": "This report describes what I found: it is not a guarantee that the file is safe. "
                         "Keep “Auto Run Python Scripts” turned off in Blender's preferences.",
                   "it": "Questo rapporto descrive ciò che ho trovato: non è una garanzia che il file sia sicuro. "
                         "Tieni disattivato «Auto Run Python Scripts» nelle preferenze di Blender."},
    "no_files": {"en": "No .blend files found.", "it": "Nessun file .blend trovato."},
    "choose_files": {"en": "Choose the files to check", "it": "Scegli i file da controllare"},
}


def text(message, language):
    """Accepts a Message or just its key."""
    if isinstance(message, str):
        message = Message(message)
    values = [text(v, language) if isinstance(v, Message) else v for v in message.values]
    return TEXTS[message.key][language].format(*values)


def system_language():
    name = (locale.getlocale()[0] or "").lower()
    return "it" if name.startswith("it") else "en"
