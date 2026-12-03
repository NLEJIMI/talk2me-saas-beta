# TALK2ME V2.3.0 – Premium Member Experience

## Asennus (V2.2.7 SaaS)
1. Varmuuskopioi nykyisen SaaS-palvelun Railway Volume ja kirjaa toimiva GitHub-commit talteen.
2. Pura ZIP ja lataa PAIVITYS-kansion kaikki tiedostot suoraan talk2me-saas-beta-repositoryn juureen (ei PAIVITYS-kansiota itsessään). Korvaa olemassa olevat samannimiset tiedostot. Älä poista muita tiedostoja.
3. Commit changes, tarkista Railwayn deployment ja /health: `{"ok":true,"build":"2.3.0-member"}`.
4. Avaa sovellus, Ctrl+F5, kirjaudu Member-tunnuksella. Creator näkee Creator Studion, Member näkee Home / Ranking / Profile. Jos Creator kuuluu jäsenenä muuhun yhteisöön, sen kohdalla näkyy jäsenen näkymä.
5. Tarkista vanhat yhteisöt, XP, palkinnot ja kuvat. Lähetä testiviesti jokaisella aiemmin toimineella alustalla (huomioi cooldown ja päiväraja).
6. Testaa yhteisövalitsin, kuukauden valinta ja profiilin nimimerkin vaihto. Profiilin salasanan vaihto vaatii nykyisen salasanan ja vähintään 12 merkkiä pitkän uuden salasanan. Muut istunnot mitätöidään, nykyinen säilyy.

## Muutokset
- Hillitty tumma SaaS-käyttöliittymä: työpöydän sivuvalikko ja jäsenen mobiilialavalikko. Markkinointitekstit ovat vain julkisella etusivulla. Yhteisön oma tagline ja kuvaus näkyvät Home/Overview-näkymässä, jos Creator on määritellyt ne.
- Käyttäjän antama TALK2ME-logo, app-kuvakkeet ja webmanifest. Ei erillistä natiivisovellusta; selaimen kotinäyttö-/asennustoiminto riippuu selaimesta. Toiminta edellyttää verkkoyhteyttä, ei offline-tilaa.
- Nykyisen jäsenen päivittäinen ja kuukausittainen XP sekä todellinen ranking nykyisestä API:sta; neljän alustan SVG-logot. Top 3 sekä kuukausiranking palkintoineen (jopa 100 sijoitusta). Päivät ja kuukaudet edelleen UTC.
- Yhteisön logo/banneri/kuvaus nykyisistä asetuksista; yhteisön vaihto tallennetaan selaimessa käyttäjäkohtaisesti. Profiilissa nimimerkin ja salasanan vaihto sekä henkilökohtaisten alustatilien hallinta. Sähköposti on vain luku -tilassa; salasanan palautus sähköpostilla ei vielä kuulu versioon.
- Ei uusia ympäristömuuttujia, ei tietokantaskeeman muutoksia. activity.py, studio.py, overlay.html, overlay.js, overlay.css ja integraatioiden OAuth/webhook-reitit pysyvät ennallaan. Uudet profiili- ja salasanareitit käyttävät nykyisiä istuntoja ja samoja Origin-tarkistuksia.

## Testaus
- 29 paikallista Python-unittest-testiä, mukaan lukien 26 aikaisempaa regressiotestiä sekä 3 uutta testiä (profiili/eristys, salasanan vaihto ja staattiset tiedostot).
- Chromiumin jäsenkäyttöliittymätesti: työpöytä, 390px mobiili, neljä logoa, ranking/palkinnot, profiili, salasanan vaihto, yhteisön vaihto. Selaimen suora paikallisverkkoyhteys estetty testiympäristössä, joten HTML/CSS/JS ajettiin offline-selaimessa, API-pyynnöt välitettiin oikeaan paikalliseen HTTP-palvelimeen ja SQLite-tietokantaan. Kuvat välitettiin data-URI:na ja selaintallennus simuloitiin. Ei todellinen verkon yli tehty selaintesti.
- Connections-näkymän regressiotesti simuloiduilla API-vastauksilla: neljä logokuvaa, Discord Connected, piilotettu diagnostiikka, Telegram-linkitys ja mobiilileveys.
- JavaScript/Python syntaksi tarkistettu. Ulkoiset palvelut ja Railway Docker-deployment eivät ole live-testattuja tässä päivityksessä. Esikatselukuvat käyttävät erillistä tilapäistä testitietokantaa, eivät tuotantodataa. Testidataa ei sisällytetä päivitykseen eikä luoda käynnistyksessä.
