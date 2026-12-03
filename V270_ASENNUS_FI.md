# TALK2ME V2.7.0 – Core Completion

Päivitys on tarkoitettu V2.6.0 SaaS-kehitysympäristöön. Älä asenna vanhaan Mybetin tuotantoon.

## Asennus
1. Ota Railwayn SaaS-Volumesta tietokantavarmuuskopio ja tallenna nykyinen GitHub-commit. SQLite-tietokannan varmistus on tehtävä SQLite-backupilla tai turvallisesti pysäytetystä palvelusta; älä kopioi vain aktiivista tietokantatiedostoa WAL:n ollessa käytössä.
2. Pura ZIP ja kopioi PAIVITYS-kansion sisältö repositoryn juureen, korvaa samannimiset. Säilytä kaikki muut nykyiset tiedostot, Volume ja Variables-arvot. Jos V2.6.0 ei ole vielä asennettu, asenna se ensin.
3. Commit ja deploy. Tarkista /health, jonka build on 2.7.0-core. Core-tietokantataulut luodaan automaattisesti; nykyisiä tauluja ei poisteta. Olemassa olevat integraatiot ja OBS-tunnisteet säilyvät.
4. Testaa nykyinen Creator/Member, XP-seuranta, yhteisön vaihtaminen, ranking, bannerit, ilmoitukset, profiilikentät, sponsorikampanjat ja OBS-linkit ennen seuraavaa päivitystä.

## Sähköposti
Valinnainen beta-toiminto: aseta Railway Variables: SMTP_HOST, SMTP_PORT (oletus 465), SMTP_FROM, sekä autentikoituun palveluun SMTP_USER ja SMTP_PASSWORD. Käytössä SMTP_SSL eli suora TLS; palvelun täytyy tukea sitä ja Railwayn ulosmenevän SMTP-yhteyden täytyy olla sallittu. Käytä vahvistettua lähettäjäosoitetta. Ei SMTP-tunnuksia ZIP:iin eikä GitHubiin. Reset- ja verify-linkit käyttävät nykyistä PUBLIC_ORIGIN-osoitetta. Salasanan palautuslinkki on voimassa 30 min, vahvistuslinkki 24 h; kertakäyttöiset tokenit tallennetaan vain hajautettuina. Reset sulkee kaikki vanhat istunnot. Email-painikkeesta voi pyytää vahvistusviestin. Vahvistusta ei vielä pakoteta eikä lähetetä automaattisesti jokaisesta rekisteröitymisestä, jotta nykyiset betatilit toimivat myös ilman SMTP:tä. Kokeile todellisella sähköpostilla, tarkista myös roskaposti. SMTP-lähetys testattu vain mockilla; todellista toimitusta, palautteita ja vahvaa väärinkäytön torjuntaa ei ole vahvistettu.

## Ranking ja palkinnot
Kuukausi vaihtuu UTC-ajassa. Päättyneen kuun arkistointi odottaa 11 minuuttia (10 min myöhäisten tapahtumien ikkuna + 1 min), minkä jälkeen taustatyö tarkistaa tilanteen minuutin välein. Myös historiallisen rankingin lukeminen tai palkintojen/ilmoitusten haku arkistoi tarvittaessa. Vanhoja palkintoja ei voi enää muuttaa; tavalliset ja sponsoripalkinnot yhdistyvät tallennettuun palkintotekstiin. Tulosjärjestys vastaa nykyistä XP Engineä, myös owner on rankattavissa, jos hänellä on XP:tä. Tasan menneissä XP:issä järjestys on liittymisaika ja tilitunniste. Arkisto sisältää kaikki positiivisen XP:n aktiiviset jäsenet arkistointihetkellä, ei vain TOP 100. Vanhojen kuukausien ensimmäinen arkistointi käyttää saatavilla olevia XP-tietoja, jäsenyyksiä ja palkintoja; ennen päivitystä poistuneita jäseniä tai aiemmin muuttuneita nimiä/palkintoja ei voida rekonstruoida luotettavasti. Katkon aikana tapahtuneet jäsenmuutokset voivat vaikuttaa ensimmäiseen arkistoon. Tarkista vanhat tulokset ennen palkintojen toimittamista. Ranking rewards -sivulla Mark delivered merkitsee koko sijoituksen palkinnon toimitetuksi (ei oikeaa maksua/toimitusta). Jäsen saa sovelluksen sisäisen ilmoituksen voitosta ja toimituksesta. Ilmoituskeskus on yhteisökohtainen, näyttää enintään 200 viimeisintä ilmoitusta, ei push- tai sähköposti-ilmoituksia.

## Muut ominaisuudet
- Creator voi julkaista enintään 10 banneria (valinnainen kuva alle 1 MB / 12 MP) sekä 100 ilmoitusta. Jäsenen etusivulla bannerikaruselli, ilmoitukset ja lukemattomien määrä. Karusellin selaus nuolipainikkeilla.
- Creator voi luoda enintään 10 aktiivista yhteisökohtaista valinnaista tekstikenttää. Arvot näkyvät jäsenelle itselleen ja yhteisön omistajalle, ei muille jäsenille. Poiskytkentä piilottaa kentän ja säilyttää arvot. Älä kerää arkaluonteista dataa.
- Uusi Creator-rekisteröinti luo yhteisön samassa tietokantatransaktiossa. Osoite muodostetaan nimestä ja yksilöllisestä tunnisteesta. Aiemmat tilit ja manuaalinen yhteisön luonti toimivat edelleen.
- Brand & settings -sivulta pääsee julkisen yhteisön brändätylle liittymissivulle (/?join=slug). Yhteisön Public-asetus pitää olla päällä. Yksityiset yhteisöt jatkavat olemassa olevilla kutsulinkeillä; niiden brändätty ennakkosivu ei kuulu tähän versioon. Beta-koodi on edelleen pakollinen.
- PWA-manifesti säilyy, uusi service worker toimii verkon kautta eikä välimuistita jäsen-, API- tai OAuth-tietoja. Offline-käyttöä ei tueta. Asennus- ja päivitystesti oikealla Android/iOS-laitteella vielä edessä.

## Testit
46 Python-yksikkö-/integraatiotestiä, JavaScriptin syntaksitarkistus, kaksi Chromium-selaintestiä paikalliseen HTTP-palvelimeen API-sillan kautta. Katso TEST_RESULTS_V270.txt. Osa aiemmista valinnaisista selain-fixtureista on vanhentunut (eri backend-versio/DOM-odotukset); käytä päivitettyä workspace-testiä ja uutta core-testiä. Ei tuotantodeployta, oikeita ulkoisia OAuth-tapahtumia, iOS/Android-asennusta, live-sähköpostia, täydellistä tietoturva-auditointia tai kuormitustestausta.

## Palautus
Tarvittaessa deploy edellisestä toimivasta GitHub-commitista. Uudet taulut jäävät tietokantaan eivätkä vanhat versiot käytä niitä. Täysi tietokantapalautus tehdään ennen päivitystä otetusta turvallisesta backupista; sen jälkeen syntyneet tiedot menetetään. Älä poista Volumea.
