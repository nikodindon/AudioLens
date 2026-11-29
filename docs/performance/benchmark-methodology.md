# Méthodologie de mesure live

`server/tools/benchmark_live.py` envoie à cadence nominale et reçoit simultanément ; aucun texte ni audio n'est enregistré dans le JSON. Utiliser une instance **isolée**, une configuration de test sans secrets de production, et uniquement des fichiers autorisés. Le script refuse par défaut le port 8765 et les hôtes distants ; pour un hôte distant explicitement autorisé, `--allow-remote` exige WSS. Ne pas publier de service sur Internet. Le jeton se transmet par `AUDIO_LENS_BENCH_TOKEN`, pas dans l'URL ou les arguments. Choisir un port local libre, vérifier sa propriété, puis lancer séparément une instance de test avec son propre fichier de configuration et un jeton fictif ; arrêter seulement ce processus de test.

```bash
cd server
# Après démarrage indépendant et vérifié d'une instance de test en 127.0.0.1:8766 :
export AUDIO_LENS_BENCH_TOKEN='<jeton-de-test>'
PYTHONPATH=. .venv/bin/python tools/benchmark_live.py \
  --url ws://127.0.0.1:8766/ws --wav /chemin/corpus-autorise.wav \
  --model tiny --source ja --target fr --mode live --frame-ms 100 \
  --warmup-runs 1 --runs 20 --output /tmp/audiolens-live.json
```

WAV PCM16 mono 16 kHz ; ajouter `--partials`, `--translate`, `--mode clip` selon l'essai. Le moteur et ses paramètres, le VAD, le device et la configuration de segmentation se règlent **sur l'instance de test**, pas par ce script ; `--profile-label` permet de les distinguer, et `ready` rapporte ce que le serveur annonce, sans prouver le modèle effectivement utilisé. Garder séparément un manifeste non sensible de configuration effective, versions, commit, charge et protocole. Un « warmup » ici est une session préalable, pas un redémarrage moteur à froid ; un vrai froid exige de recréer l'instance isolée. Ne pas changer les paramètres d'une instance partagée.

Le JSON comporte p50, p95, p99, maximum et effectif ; les percentiles élevés sont signalés fragiles sous 100 observations. Les répétitions courtes ne prouvent pas une absence de retard sur 30 minutes. `estimated_media_lag_ms` soustrait à l'arrivée locale le timestamp média renvoyé par le serveur : il peut dériver à cause des silences tronqués. Ce n'est ni une latence acoustique exacte, ni la latence de l'overlay. Aucun accusé de réception audio par trame n'existe ; les octets acceptés côté client et les anomalies d'ID ne démontrent pas l'absence de pertes. La taille du tampon TCP échantillonné ne couvre pas les buffers OkHttp, réseau et serveur. L'absence de final peut avoir de nombreuses causes ; un test de qualité nécessite une référence indépendante.

La télémétrie serveur s'active uniquement avec `AUDIO_LENS_METRICS=1` sur l'instance de test. Elle journalise un horodatage monotone local, un identifiant de session éphémère, des durées, les tailles de trames et les ID de résultats, jamais leur texte. Les étapes incluent VAD, attente/inférence STT, traduction, envoi, chargement ou recherche en cache et finalisation. Le journal peut être volumineux. Le chargement précède la création de session et ne lui est pas encore corrélé. Les métriques Android, activées dans les réglages, échantillonnent la fin de lecture PCM et la file, puis mesurent la réception jusqu'à la mise à jour de la vue. Ce n'est pas l'instant de capture matériel ni une preuve de présentation à l'écran. Ne jamais soustraire les horloges monotones des deux machines.

## Corpus et qualité

Créer un manifeste local : licence/source, langue, durée, type, référence et consentement. Classes : japonais synthétique, naturel lent, cuisine, naturel rapide, conversation, reportage, parole avec musique ; anglais, russe, silence/bruit. Ne pas commiter des contenus aux droits incertains ni utiliser de conversations privées. Constituer des références manuelles et calculer le CER japonais après normalisation Unicode NFC, suppression documentée des espaces et ponctuation, sans romanisation ; publier la version de normalisation. Relecture humaine : négations, nombres, unités, ingrédients, expressions culinaires et fidélité sémantique de la traduction, omissions et hallucinations. Une similarité littérale ne suffit pas. Aucun corpus japonais naturel autorisé n'a encore été qualifié pour ce sprint.

Mesure VAD légère exécutée le 29 novembre, sans réseau :

```bash
cd server
nice -n 19 env PYTHONPATH=. OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 \
  .venv/bin/python tools/benchmark_vad_ab.py --runs 3 --frame-ms 100 \
  --silence-ms 200 --output /tmp/audiolens-v02-vad.json
```

### Précision depuis Sprint 01B

Sur le serveur corrigé, la chronologie `final` utilise les échantillons PCM entiers reçus et ne compresse plus les silences retirés entre segments. Elle commence néanmoins au début du tampon, pas au début acoustique de parole, et la fin à l'arrêt peut inclure du silence. Elle mesure le calendrier du média, pas une fin de parole exacte. Le benchmark enregistre les métadonnées effectives de chaque final ; l'absence de ces champs sur un serveur antérieur interdit d'affirmer le modèle réellement utilisé. Les métriques serveur restent groupées par session, sans corrélation systématique des durées STT aux identifiants de segment. Le benchmark ne garantit pas encore la mesure de toutes les files, du retard du dernier mot ou des pertes acoustiques.
