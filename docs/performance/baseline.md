# Baseline de performance — Sprint 01

## Résultats réellement disponibles

Les mesures reproductibles du 1 novembre 2026 sont historiques, pas une nouvelle mesure japonaise ni une validation du HEAD actuel : voir [benchmark WebSocket](../benchmark-real-ws-2026-11-01.md), [A/B Whisper et VAD](../performance-ab-2026-11-01.md) et leurs JSON. CPU i5-8300H, modèle tiny int8 déjà local, un thread, anglais synthétique, traduction désactivée, serveur loopback isolé.

| Étape | Médiane | p95 | Échantillons |
|---|---:|---:|---:|
| VAD par trame | 3,319 ms | 6,704 ms | 201 |
| Attente sémaphore | 0,005 ms | 0,007 ms | 10 |
| Inférence Whisper complète | 797,248 ms | 878,140 ms | 10 |
| Stop vers fermeture | 841,808 ms | 1 003,066 ms | 5 |
| Final moins fin de segment serveur | 1 290,271 ms | 1 343,421 ms | 6 |

Les p95 sur 5–10 observations ne sont pas robustes. La dernière ligne n'est pas une mesure acoustique exacte ; aucune traduction réelle, voix japonaise, overlay ni GPU dans ce résultat. A/B sur 20 paires : le déplacement du générateur hors de la boucle a réduit la médiane du retard maximal du heartbeat de 824 ms à 0,575 ms ; le test WebSocket ne démontre pas un gain de latence finale (776 vs 782 ms médian). Le VAD incrémental expérimental réduit le CPU des préfixes de 313 à 45 ms sur un scénario, sans qualification suffisante de segmentation.

## Ce qui reste inconnu

L'accumulation audio dépend de la parole, du VAD et de l'attente de silence ; aucun relevé aligné sur la parole naturelle n'est disponible. Coût total des partiels, traduction réelle, croissance du retard, GPU actuellement utilisable et répartition optimale entre machines ne sont pas quantifiés. Impossible de dire si Whisper ou la traduction domine ni de promettre une latence sans matériel supplémentaire. Le service 8765 n'écoute pas au contrôle de ce sprint ; GPU et CPU sont déjà occupés ; machine B et ses charges ne sont pas identifiées de façon vérifiable. Aucun benchmark GPU ou requête au traducteur partagé n'a été lancé. Une qualification japonaise est nécessaire avant d'évaluer les objectifs v0.2.

Hiérarchie **hypothétique**, à confirmer : sérialisation traduction/réception et backlog (gain potentiellement fort, risque élevé), partiels redondants (gain moyen à fort, risque fonctionnel limité à mesurer), VAD répété (gain CPU mesuré sur synthétique, risque segmentation), sélection réelle du modèle (correction indispensable avant comparaison). La réactivité asyncio est déjà corrigée sur dev.

## Mesure complémentaire du 29 novembre

Un essai **réel VAD seul**, sans serveur ni GPU, a été exécuté avec `nice 19`, un thread et le signal synthétique de `benchmark_vad_ab.py` : trois répétitions de cinq secondes par trames de 100 ms, silence 200 ms. CPU total médian des préfixes : **433,22 ms** pour l'algorithme actuel contre **55,32 ms** pour le candidat expérimental ; aucun désaccord de seuil ni de drapeau final dans ces trois essais. La médiane par préfixe du VAD complet monte d'environ 1,85 ms à la première seconde à 15–16 ms à la cinquième. [Données brutes](vad-sprint01.json). Trois répétitions ne permettent pas d'estimer une p95 fiable, ni de qualifier un VAD sur la parole japonaise, la musique ou les frontières réelles. Le candidat n'est pas intégré au serveur.

## Qualification matérielle 01B — 29 novembre

La GTX 1050 de la machine A présente 4 Gio, environ 617 Mio occupés et 3415 Mio libres, avec une activité de 19 % au contrôle et Sunshine présent ; pilote 580.178.04, toolkit CUDA 12.0. La machine B indiquée par le propriétaire répond via Tailscale avec un trajet direct et environ 12 ms d'aller-retour sur un contrôle ponctuel. L'accès SSH préconfiguré n'a pas abouti : CPU, mémoire, GPU, VRAM, modèles et services de B ne sont pas indépendamment vérifiés. Aucune charge n'a été imposée à son endpoint Gemma partagé. Le téléphone détecté par ADB n'est pas autorisé ; aucune interaction modifiant son état n'a été faite.

Aucune baseline japonaise GPU ou traduction réelle n'a encore été mesurée : ne pas extrapoler les mesures historiques. Les essais matériels exigent une fenêtre autorisée et un contrôle préalable des charges. Les métadonnées d'inférence ajoutées aux finaux et la chronologie échantillon corrigée ne rendent pas les anciennes mesures équivalentes aux nouvelles.

L'expérimentation VAD a également été étendue à une répétition synthétique par durée, trames 100 ms : 2 s **82/26 ms**, 5 s **496/72 ms**, 10 s **2016/148 ms**, 12 s **2809/171 ms** (CPU cumulé complet/candidat, arrondi). Aucun désaccord de seuil sur ces essais. [Données brutes](vad-sprint01b.json). Une seule répétition par durée, sans parole japonaise naturelle, fragments irréguliers ni qualification des transitions intersessions : cela ne valide pas les frontières de segment ni une p95. Le VAD expérimental reste hors production.
