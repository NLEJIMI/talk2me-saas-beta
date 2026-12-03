# TALK2ME V2.2.7 – Telegram & Twitch

Asenna V2.2.6:n päälle. Varmuuskopioi SaaS-Volume. Kopioi PAIVITYS-kansion kaikki tiedostot SaaS-repositoryn juureen, korvaa vanhat tiedostot, commit ja Railway deployment. Tarkista /health: 2.2.7-integrations. Ctrl+F5. Ei uusia ympäristömuuttujia tai tietokantaskeemamuutoksia. Älä muuta vanhan Mybet-palvelun webhookeja.

## Telegram

Alustan oma TELEGRAM_BOT_TOKEN säilyy Railwaylla. Creator ei syötä tokenia tai ryhmätunnusta. Jos botilla on vieras webhook, suojaus estää sen ylikirjoittamisen kuten ennen.

1. Jos alustan botti ei ole ryhmän ylläpitäjä: BotFather /setprivacy → valitse alustan botti → Disable. Jos se oli jo ryhmässä asetusta muutettaessa, poista ja lisää se uudelleen, jotta privacy-asetus tulee voimaan. Botin ei tarvitse olla admin. Ryhmän käyttäjän, joka yhdistää ryhmän, tulee olla omistaja tai admin.
2. Connections → Telegram → Connect/Reconnect. Vanha ryhmävalintalinkki säilyy, mutta ei pyydä admin-oikeuksia.
3. Jos ryhmä ei näy Telegramin listalla, käytä kortissa näkyvää Copy command -painiketta. Lähetä koko kertakäyttöinen komento ryhmään omalla käyttäjäprofiililla (ei anonyyminä adminina). Älä jaa komentoa muualle. Voimassa 10 minuuttia.
4. Check group → tarkista ryhmän nimi → Finish connection. Seuranta aktivoidaan automaattisesti. Jos sivu latautui uudelleen ennen komennon lähettämistä, paina Connect uudelleen ja käytä uutta komentoa.
5. Linkitä Memberin henkilökohtainen Telegram-tili, lähetä tavallinen viesti ja tarkista XP.

## Twitch

Aiempi EventSub GET käytti sekä type- että user_id-suodatinta, vaikka Twitch sallii vain yhden. Nyt käytetään user_id-suodatinta, sivutusta ja paikallista tilaustyypin tarkistusta. Virheestä näytetään HTTP-koodi ja turvallinen selite; tokeneita tai raakaa API-vastausta ei julkaista.

Connections → Twitch → Enable tracking. Jos HTTP 403, Reconnect, hyväksy chat-valtuudet ja yritä uudelleen. OAuth-paluureitti säilyy /oauth/twitch/callback. EventSub-reitti säilyy /hooks/twitch/<community_id>. Twitch Developer Consoleen ei lisätä webhookia manuaalisesti. Mahdollisia vieraita tilauksia ei poisteta automaattisesti.

## Testaus

26 Python-testiä läpäisty: python -m unittest -q test_foundation test_studio test_activity test_shared_telegram. Chromium-simulaatio test_connections_ui_optional.py läpäisty, mukaan lukien komento, Check group, ryhmän vahvistus ja mobiilileveys. Python/JS-syntaksi tarkistettu. Todellisia Twitch- tai Telegram-API-yhteyksiä ei testattu, eikä tuotantopalvelua muutettu.
