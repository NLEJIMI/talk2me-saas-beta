# TALK2ME V2.2.5 – Discord installation verification

Asenna V2.2.4:n (tai V2.2.3:n) päälle. Varmuuskopioi SaaS-volume. Pura ZIP ja korvaa PAIVITYS-kansion tiedostot SaaS-repositoryn juuressa; ei muutoksia vanhaan Mybet-projektiin. Älä muuta Railway Variables -arvoja. Tarkista /health: build 2.2.5-discord. Ctrl+F5.

Creator Studio → Connections → Discord. Avaa jo linkitetty palvelin; ensimmäinen tarkistus tehdään automaattisesti. Verify with Discord tekee uuden suoran REST-tarkistuksen. Botin identiteetti ja Application ID haetaan botin tokenilla, ja jäsenyys tarkistetaan valitusta palvelimesta. Gatewayn ja RESTin tulokset näkyvät erikseen. REST-virhe ei tarkoita automaattisesti puuttuvaa jäsenyyttä. Tulosta pidetään muistissa enintään 5 minuuttia. Review bot installation / Install bot avaa bot + applications.commands -asennuslinkin oikealle palvelimelle, vain View Channels -oikeudella. Palaa TALK2ME:hen ja paina Verify with Discord tarvittaessa. Open Discord server avaa valitun palvelimen. Kaikkien saavutettavien kanavien seuranta jatkuu entisellään; yksityisten kanavien oikeuksia ei ohiteta.

Jos REST vahvistaa jäsenyyden mutta botti ei näy kanavan listassa, tarkista Discord Server Settings → Members sekä botin kanava- ja kategoriaoikeudet. Jos REST ja Gateway ovat eri mieltä, älä oleta seurannan toimivan. Tarkista myös viestillä ja jäsenen XP:llä. Älä lähetä tokenia. Älä poista vanhaa Mybet-bottia.

Ei tietokantaskeemamuutoksia. Ei ulkoisia live-API-testejä. 22 paikallista Python-testiä, JS-syntaksi ja Chromium DOM -testi simuloiduilla API-vastauksilla läpäisty.
