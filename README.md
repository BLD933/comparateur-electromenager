# Comparateur intelligent des prix d’électroménager

Projet de fin de module **Data Science — 2ᵉ année GIS, EHTP**.

**Équipe :** Mohammed Bouloud et Maryam Hajjy.

## Objectif

Développer une application web permettant de comparer les prix d’un même appareil électroménager entre plusieurs enseignes et d’estimer la probabilité d’une baisse de prix, afin d’aider les consommateurs à choisir **où et quand acheter**.

## Sujet et fonctionnalités attendues

Le sujet n° 5 du capstone comporte deux tâches de modélisation :

1. **Appariement des produits :** déterminer si deux fiches provenant d’enseignes différentes décrivent le même produit, malgré des noms ou descriptions différents.
2. **Prédiction des baisses de prix :** prédire si le prix d’un produit diminuera d’au moins **10 % dans les 15 jours**.

L’application doit permettre de rechercher ou sélectionner un produit, de comparer ses offres et d’afficher les prédictions séparément des prix observés.

Une **carte géospatiale** doit être intégrée à l’application déployée. Le sujet propose une carte des magasins proches de l’utilisateur, colorés selon le prix et la disponibilité du produit choisi. Les prix et stocks en magasin ne seront affichés comme vérifiés que si les données les confirment.

## Données

- **Volume attendu :** 500 à 1 000 produits avec leurs prix dans différentes enseignes, et non simplement 500 à 1 000 observations.
- **Collecte :** données réelles issues de sources hétérogènes ; le sujet prévoit un scraping quotidien.
- **Enseignes citées à titre d’exemple :** Electroplanet, Jumia, Marjane et Biougnach. Leur intégration reste à vérifier.
- **Variables indicatives :** marque, référence, capacité, classe énergétique, prix, prix barré, enseigne, période promotionnelle et historique des prix.

L’équipe prévoit d’utiliser des **observations historiques horodatées** pour entraîner et évaluer la prédiction à 15 jours sans attendre de nouveaux résultats futurs. Leur disponibilité, leur provenance et leur couverture restent à valider. Un prix barré ne constitue pas, à lui seul, un historique vérifié.

Les règles de calcul de la baisse — prix de référence, enseigne, frais, promotions et limites de la fenêtre — devront être explicites. Les fenêtres historiques incomplètes seront traitées comme inconnues, pas comme des absences de baisse.

## Démarche et évaluation

Le travail suivra les six phases **CRISP-DM** : compréhension du métier, compréhension des données, préparation, modélisation, évaluation et déploiement.

Le cahier des charges demande :

- la comparaison d’au moins **trois modèles** ; l’application de ce minimum par tâche ou à l’ensemble du projet reste à clarifier avec l’enseignant ;
- une validation croisée et des métriques justifiées ;
- une interprétation des résultats, par exemple avec SHAP ou l’importance des variables.

L’évaluation devra éviter les fuites liées aux doublons de produits et à l’utilisation d’informations futures pour prédire les prix.

## Livrables et échéances

- Rapport comprenant la note de cadrage et l’ensemble des phases CRISP-DM.
- Jeu de données structuré.
- Application web déployée et documentée.
- Dépôt GitHub contenant les livrables et le lien de l’application.
- Soutenance de **15 minutes**.

**Remise : avant le 12 décembre 2026.** Le chef d’équipe transmet le lien GitHub dans l’espace de conversation Teams à `fadil@ehtp.ac.ma`, conformément au sujet.

**Soutenance et contrôle d’évaluation du cours : le 14 décembre 2026.**

## Organisation du travail

- [Liste complète des tâches](TASKS.md).
- [Tâches de Mohammed Bouloud](Mohammed_Bouloud.md) : collecte, historiques, prédiction des baisses et déploiement.
- [Tâches de Maryam Hajjy — français](Maryam_Hajjy_FR.md) : appariement, interface, carte et assemblage du rapport/de la présentation.
- [Tâches de Maryam Hajjy — anglais](Maryam_Hajjy.md).

Les fichiers individuels précisent les responsabilités partagées et les échanges nécessaires entre les deux membres.

## État du projet

Le dépôt contient actuellement les documents de cadrage et de planification. Aucun code applicatif, jeu de données ou modèle n’est encore fourni ; la pile technique et les commandes d’installation seront documentées après leur mise en place.

## Documents de référence

- [Sujet officiel du capstone](Capstone%20Project%20Data-Science%20GIS-v2026.pdf) : consignes générales et sujet n° 5.
- [Consignes et dates](instructions.md).
- [Guide du dépôt pour les assistants de développement](AGENTS.md).
