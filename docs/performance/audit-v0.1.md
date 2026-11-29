# Audit du pipeline — Sprint 01

Référence examinée : `dev` au départ `8e1cc1e`, issue de `main` `8c46133`. Le fichier `session.py` comportait déjà des modifications locales non commitées ; les observations structurelles ci-dessous concernent aussi son contenu suivi. `translate/openai.py` comporte également des modifications locales : elles ne sont pas incluses dans ce sprint. Ne pas assimiler les fichiers présents sur disque au code d'un processus déjà lancé.

## Parcours et audit des hypothèses

Android : `MainActivity` demande l'autorisation, `AudioPlaybackCapture` lit PCM mono 16 kHz, `CaptureService` crée le client et l'overlay, `LiveWebSocketClient` utilise OkHttp. Serveur : `main.py` reçoit `start`, charge le modèle, puis `_run_session` reçoit et traite les trames ; `Session.process` applique VAD, STT et traduction ; les finaux reviennent par WebSocket.

| Hypothèse | Constat sur dev |
|---|---|
| Partiels inutilisés | Confirmé : Android demande les partiels en live et `CaptureService` modifie seulement son état, pas le texte de l'overlay ; `Session._emit_partial` appelle Whisper. Une désactivation pourrait modifier d'autres clients : évaluer avant correction. |
| Réception couplée | Confirmé : `main._run_session` attend `session.process()` puis les envois avant `receive()` suivant. Les buffers intermédiaires ne sont pas observés en totalité. |
| Générateur Whisper dans asyncio | Réfuté sur ce HEAD : `WhisperEngine.transcribe` exécute `model.transcribe` **et** l'itération dans un thread ; sémaphore et annulation sont testés. L'audit sur main était antérieur au commit `4c3f7c6`. |
| Traduction séquentielle | Confirmé : `Session._translate` attend le résultat avant `final`. OpenAI utilise `urllib`, réponse complète et pas de pool explicite ; code suivi : timeout 30 s et max_tokens 2048. Le fichier local non commité change notamment max_tokens à 32 : ne pas confondre les deux. |
| Segmentation | `session.py` attend le silence ou max_segment_s ; exemple 400 ms / 12 s. La configuration privée sur disque indiquait 500 ms / 5 s, sans preuve qu'un processus actuel l'utilise. |
| VAD répété | Confirmé : `_concat_current` puis `_vad_probs` réévaluent le préfixe ; essai incrémental antérieur prometteur mais non qualifié sur corpus varié. |
| Backpressure Android | `AudioQueuePolicy` borne la file OkHttp à 256 000 octets ; l'échec d'envoi arrête la capture avec erreur visible. Pas de reconnexion automatique ni d'identification d'un changement de vidéo ; le start et l'audio peuvent être mis en file avant `ready`. |
| Durées et sessions longues | `audio_seconds` combine durées validées et tampon courant ; la remise à zéro après silence tronqué peut sous-estimer le temps réel. L'exemple limite à 300 s, le fichier local à 3600 s. Ce n'est pas une limite de durée murale garantie ; le mode clip conserve l'audio jusqu'à finalisation. Pas de qualification 30 minutes. |
| Modèle demandé | Risque confirmé par lecture : `main` appelle `ensure_model(message.whisper_model)` pour `ready`, mais `Session` ne transmet pas ce modèle à `transcribe`, qui rappelle `ensure_model(None)` : le défaut configuré peut être utilisé. `ready` ne prouve donc pas le modèle de chaque inférence ; `/transcribe` présente aussi ce risque. |

Voir `server/app/main.py`, `session.py`, `stt.py`, `protocol.py`, `translate/`, `android/app/src/main/java/dev/audiolens/capture/` et `network/`. Les tests actuels ne valident pas le parcours sur téléphone. Aucun mécanisme de synchronisation des horloges intermachines n'est établi. Les temps de segment serveur ne sont pas des repères acoustiques fiables après suppressions de silence.

## État de l'environnement observé

Le 29 novembre 2026 : port local 8765 sans écoute ; aucun serveur AudioLens actif identifié. Configuration privée sur disque : modèle small auto, beam 8, traduction OpenAI compatible vers fr. Cela ne démontre ni le modèle chargé, ni un endpoint en service. GTX 1050 : 4096 Mio, environ 593 Mio occupés, 3440 Mio libres, activité 23 %, un processus Sunshine ; pilote 580.178.04. Charge CPU d'environ 4,7 sur 4 cœurs. Tailscale fonctionne et voit quatre pairs en ligne, sans identification attestée de la machine B ni de sa charge GPU. Aucun benchmark GPU, ni appel au traducteur partagé, ni inspection intrusive de machine distante n'a été réalisé. Les ressources évoluent ; revérifier avant chaque essai.
