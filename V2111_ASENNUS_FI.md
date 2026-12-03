# TALK2ME V2.11.1 – Raffle & Connections hotfix

Lähtöversio V2.11.0. Kopioi `PAIVITYS/`-kansion sisältö GitHub-repositoryn juureen ja korvaa samannimiset tiedostot. Deploy Railwayhin ja tarkista `/health`: `{"ok":true,"build":"2.11.1-hotfix"}`. Lataa sovellus uudelleen (Ctrl+F5 tarvittaessa).

## Giveaway Studio
- Open raffle window yrittää avata erillisen selainikkunan synkronisesti käyttäjän klikkauksesta. Jos popup estyy tai avaus heittää virheen, sama raffle-osoite avataan nykyiseen välilehteen.
- Open here on suora vaihtoehtoinen linkki ilman popupia. Back to Live Studio palauttaa hallintanäkymään.
- Sama yhteisö, osallistujat, kolme animaatiota, arvontahistoria ja OBS-osoite säilyvät. Ei tietokantamuutoksia. Ei uusia ympäristömuuttujia. Älä kierrätä OBS-URL:ia.
- Jos kirjautuminen puuttuu, raffle avaa kirjautumisdialogin. Omistajan oikeudet vaaditaan edelleen.

## Connections
- Creatorille vain Platforms ja Message tracking. My linked accounts poistettu. Vanha personal-URL ohjaa omistajan Platforms-näkymään.
- Memberin henkilökohtaiset yhteydet säilyvät Profile-näkymässä. OAuth-paluu ohjaa sinne. Olemassa olevia tunnuksia tai linkityksiä ei poisteta; rajapintojen käyttöoikeuksia ei muutettu tässä käyttöliittymäkorjauksessa.

## Varmistus
1. Creator: Connections näyttää kaksi välilehteä. Tarkista alustayhteyksien ja viestiseurannan säilyminen.
2. Live Studio: Open raffle window avaa arvonnan. Testaa myös Open here ja Back to Live Studio. Jos popup on estetty, arvonta avautuu samaan välilehteen.
3. Member: Profile näyttää edelleen Social connections ja neljä alustaa.
4. Vertaa OBS URL:ia ennen ja jälkeen päivityksen. Animaatiovalinta ei muuta URL:ia.

Paikalliset testit: kuusi V2.11-beta-palvelintestiä. Suora selaimen verkko-osoitenavigointi estyi testisandboxissa; selaimen popup-haarat testataan simuloidulla ikkunaobjektilla ja näkymät paikallisen API-sillan kautta. Railwayn, oikean popupin ja OBS:n tuotantotestaus jää tehtäväksi.
