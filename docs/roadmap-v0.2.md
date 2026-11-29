# AudioLens v0.2 — feuille de route adaptable

Les objectifs de latence sont des hypothèses à qualifier sur corpus japonais et téléphone ; la qualité et la stabilité restent prioritaires.

1. **Baseline et audit** : état réel, télémétrie privée, rejeu live, corpus et limites ; obtenir ensuite des mesures matérielles autorisées.
2. **Quick wins** : mesurer les partiels non affichés, vérifier la sélection effective du modèle, paramétrer la langue, étudier beam et préchauffage ; comparer qualité et charge.
3. **Pipeline asynchrone** : réception découplée, files bornées, ordre, annulation et résultats périmés, sans perdre la complétude du clip.
4. **Streaming STT et segmentation** : VAD incrémental qualifié, fenêtres, déduplication, partiels stables et étude de moteurs réellement streaming.
5. **Traduction distribuée** : modèles et licences, endpoints persistants, délais, profils et mesures sur les deux machines sans affecter les services.
6. **Expérience Android** : overlay bilingue progressif, retard, retour au direct, reconnexion et sessions longues.
7. **Qualification réelle** : téléphone, TikTok et YouTube japonais, réseau, 30 minutes, qualité humaine, comparaison v0.1/v0.2 et préparation de release.

Ne pas imposer le déploiement distribué : une seule machine ou un serveur distant doit rester possible. Chaque sprint est conditionné aux observations et tests du précédent.
