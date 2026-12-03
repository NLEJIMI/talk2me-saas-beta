# TALK2ME V2.11.0 — Workspace & Private Beta hardening

## Lähtöversio ja asennus

Paketti on tarkoitettu V2.10.0 Growth Completion -version päälle (kaikki aikaisemmat päivitykset tarvitaan). Se ei koske erillistä vanhaa Mybetin V1.9.x-tuotantoversiota.

1. Lopeta mahdolliset käynnissä olevat arvonnat ja anna voittajien vastausajan päättyä ennen deployta. Ota Railwayn nykyisestä SaaS-tietokannasta varmuuskopio erilliselle tallennuspaikalle. Älä poista tai vaihda `/beta-data`-volumea. Säilytä myös edellinen GitHub-commit ja nykyinen integraatioiden salausavain sekä ympäristömuuttujat.
2. Pura ZIP. Kopioi `PAIVITYS/`-kansion sisältö repositoryn juureen ja korvaa samannimiset tiedostot. Uusi `beta.py` tulee samaan kansioon kuin `server.py`. Dockerfile ja Railway-konfiguraatio kuuluvat mukaan.
3. Deploy. Ennen ensimmäistä migraatiota käynnistys ottaa vanhasta SaaS-tietokannasta automaattisen eheystarkistetun snapshotin `/beta-data/backups/pre-v2110-*.sqlite3`. Jos snapshot ei onnistu, käynnistys keskeytyy. Älä luota tähän ainoana varmuuskopiona.
4. `/health` vastaa `{"ok":true,"build":"2.11.0-beta"}`. `/ready` vastaa `{"ok":true}` kun tietokannan kevyt lukutesti onnistuu. Railway healthcheck on nyt `/ready`.
5. Lataa sovellus uudestaan. Jos vanha UI jää selaimeen, tee hard refresh. Uusien asetusten vuoksi ei tarvita uusia Railway-muuttujia.

## Yksi Giveaway Studio

Creator Studio → Live Studio → Open raffle window. Painike avaa erillisen selainikkunan; selaimen popup-estossa avaa linkki uuteen välilehteen (Ctrl/Cmd + klikkaus). Ikkuna käyttää samaa kirjautunutta tiliä ja vaatii kyseisen yhteisön omistajan oikeudet. OBS ei tarvitse kirjautumista, mutta lähteen pitkä tunniste on salainen.

Kopioi Live Studion **yksi** OBS-linkki. Aseta Browser Source 1920 × 1080; tausta on läpinäkyvä. Sama osoite toimii Mystery Cases-, Lucky Cards- ja Slot Machine Draw -animaatioilla. Valitse animaatio Draw control -valikosta ja paina Start Draw. Animaation vaihto ei muuta OBS-osoitetta. Hotkey, animaation kesto ja äänet tallennetaan Save settings -painikkeella. Asetuksia ei muuteta kesken arvonnan. Rotate URL on erillinen turvatoiminto, joka tietoisesti mitätöi vanhan osoitteen.

Osallistujat ja historia ovat yhteisiä. Start Draw säilyttää osallistujat. Winner did not respond poistaa vastaamattoman voittajan, minkä jälkeen seuraavan arvonnan voi aloittaa. Reset participants tyhjentää listan, ei historiaa. Käynnissä oleva arvonta voidaan keskeyttää. Kick-chatin voittajaviestit tarvitsevat olemassa olevan valtuutuksen, jossa on `chat:write`.

### V2.9/V2.10-arvontojen siirtymä

- V2.9:n erillisistä Cases/Cards/Slots-työkaluista tulee yksi Giveaway Studio. Cases-lähteen nykyinen pitkä token säilytetään (jos lähde oli olemassa). Vanhojen Cards- ja Slots-lähteiden näyttö poistetaan käytöstä ja ne palauttavat piilotetun tilan, jotta OBS ei näytä samaa arvontaa useaan kertaan. Vanha erillinen `overlay/`-manuaaliarvonta jää historiaan ja piilotetaan.
- Käytä OBS:ssä jatkossa vain yhtä Live Studiosta kopioitua lähdettä. Jos käytit aikaisemmin Cards-, Slots- tai manuaalilähdettä, vaihda sen URL uuteen yhteiseen URL:iin kerran. Vanhan V1.9.x Mybet -instanssin osoitteita ei muuteta tässä paketissa.
- Kolmen työkalun osallistujalistat yhdistetään. Sama Kick-tunniste tai samanniminen manuaalinen osallistuja yhdistetään; eri Kick-tunnisteita ei yhdistetä. Vanhan manuaaliarvonnan nimet siirretään, jos ne täyttävät uuden työkalun nimen pituusrajan (1–60 merkkiä). Yhdistämisen jälkeen listalla voi olla yli 200 nimeä, uusia ei voi lisätä ennen kuin listalla on jälleen alle 200. Valitse Reset participants jos haluat aloittaa tyhjästä.
- Aiemmat arvontahistoriat ja chat-tilat siirretään yhteiseen historiaan. Cards/Slots/manuaalihistorian kierrosnumerot numeroidaan uudelleen. Käyttöliittymä näyttää viimeisimmät 50 riviä. Asetukset otetaan viimeksi käytetystä animaatiosta. Vanhat avoimet keräykset suljetaan ja käynnissä olevat arvonnat merkitään keskeytetyiksi; osallistujat säilyvät. Keskeneräisten arvontojen tuloksia ei toimiteta automaattisesti. Migraatio on transaktion sisällä, ja per yhteisö on pysyvä migraatiomerkintä, joten sitä ei suoriteta uudelleen restartissa.
- Uusi rakenne ei ole yhteensopiva vanhemman ohjelman kolmen erillisen live-työkalun hallintamallin kanssa. Rollback: pysäytä sovellus, palauta ennen päivitystä otettu koko SQLite-snapshot (älä sekoita vanhaan WAL/SHM-tiedostoja), palauta edellinen koodiversio ja käynnistä. Palautus menettää snapshotin jälkeen tehdyt muutokset. Testaa palautus ensin kopiossa.

## Käyttöliittymän vastuunjako

| Päävalikko | Sisältö |
| --- | --- |
| Overview | Yhteisön tunnusluvut ja käyttöönoton tila |
| Community | Branding, Members, Content, Profile fields, Growth & invitations |
| Connections | Platforms, Message tracking, My linked accounts |
| Engagement | Activity & XP, Ranking rewards, Competitions |
| Widgets | Widget Library, Mission content |
| Live Studio | Yksi Giveaway Studio, yksi OBS source |
| Sponsors | Sponsor campaigns |

Connections: yhteisökanavat, viestitapahtumien seuranta ja henkilökohtaiset identiteetit on erotettu. Kanavakortin Manage tracking vie seurannan asetuksiin eikä muuta seurantaa piilossa. Growth & invitations sisältää Discover-asetukset, jäsenkutsut (kertakäyttöinen yksityinen kutsu) ja henkilökohtaisiin kutsuihin liittyvän analytiikan. Widget Library on ainoa aktivointikytkimen paikka; hammasratas avaa asetukset. Mission content on widget-osiossa, ja tehtäväkortin Manage… content esivalitsee oikean tehtävätyypin. XP Enginen laskentasäännöt, jäsenen näkymät, integraatioiden tunnukset ja pelien XP-mekaniikka eivät muutu. Tilaus ja käyttäjätili pysyvät tilivalikossa.

## Varmuuskopiot ja seuranta

Päivittäinen SQLite Online Backup -snapshot samaan `/beta-data/backups/`-kansioon, 7 viimeisimmän päiväkohtaisen snapshotin säilytys. Pre-upgrade-snapshotteja ei poisteta automaattisella päiväsiivouksella. Snapshot ei sisällä Railwayn ympäristömuuttujia, eikä sama volume suojaa sen menetykseltä. Siirrä kopiot turvallisesti erilliseen tallennuspaikkaan ja säilytä salausavain erillään. Lokit sisältävät minuutin välein pyyntömäärät, 5xx-virhemäärät ja 429-rajoitukset, eivät URL-osoitteita tai tunnuksia. `/ready` ei todista ulkoisten integraatioiden toimivuutta. Ulkoinen hälytysjärjestelmä ja offsite-varmistus eivät sisälly.

## Testaus

Aja repositoryn juuressa:

```
python -m unittest -q test_foundation test_studio test_activity test_shared_telegram test_member
python -m unittest -q test_missions test_growth test_commercial test_core test_widgets test_workspace_limit test_live_tools test_growth_completion
python -m unittest -q test_beta211
python load_beta211.py
node --check ui.js
```

Valinnainen `python browser_beta211.py` vaatii Playwrightin ja Chromiumin. Se käyttää paikallista API-testisiltaa; testaa erillisen raffle-ikkunan URL:iin avautuvan sivun, ei selainten popup-politiikkaa. Kuvakaappaukset ovat testidatalla renderöityjä. Suora selaimen verkkoyhteys, fyysiset iOS/Android-laitteet, oikea OBS, Kick-viestit, Twitch/Discord/Telegram, SMTP ja Railway eivät ole paikallisten testien todentamia.

## Hyväksyntälista ennen ulkopuolista beta-Creatoria

- [ ] Varmuuskopio erillisessä säilytyspaikassa ja palautus erilliseen ympäristöön.
- [ ] Uusi Creator rekisteröityy ja saa yhden yhteisön, uusi Member liittyy ja vaihtaa yhteisöä.
- [ ] Kaikki neljä alustayhteyttä toimivat oikeissa yhteisöissä, XP-tapahtumat kirjautuvat ja tuplat eivät kirjaudu kahdesti.
- [ ] Aseta uusi tai olemassa oleva yhtenäinen Giveaway OBS-linkki; kolme animaatiota, ääni, osallistujat, 30 s vastausikkuna ja chat-viestit testattu lähetyksessä.
- [ ] Widgetien aktivointi ja XP-pelien toiminta oikeassa lähetyksessä. XP-pelien palkintojen ja ikärajojen/sääntelyn tarkastus ennen niiden aktivointia ulkopuolisille jäsenille.
- [ ] Live Now todellisilla kanavilla; kutsut, kilpailulinkit ja julkiset/yksityiset oikeudet.
- [ ] SMTP-tunnukset ja oikeat sähköpostitoimitukset. Yksityisten yhteisöjen brändätyt liittymissivut vielä erillinen tehtävä.
- [ ] Android, iOS, desktop, PWA-asennus ja päivitykset. Selainikkunan avautuminen oikealla laitteella.
- [ ] Beta-käyttöehdot, tietosuojaseloste, valvonta ja kuormitustestaus Railwayn oikealla kapasiteetilla; ensimmäinen ulkopuolinen yhteisö ja palautteen kerääminen.

Paketti on V2.11.0:n paikallinen rakenteellinen korjaus ja beta-valmistelu, ei vielä ulkopuolisen betan hyväksytty julkaisu. Blackjackin vanha pelaajajono/automaattiset chat-vastaukset, muut kuin Kick-arvontachatit, maksuliikenne ja Mybetin V1.9.x-migraatio ovat edelleen erillisiä tehtäviä.
