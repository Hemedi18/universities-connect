# U-Connect kwa Android

App ya Flutter inatumia data ya tovuti ya Django kupitia `/api/v1/`. Mnunuzi anaweza kutafuta bidhaa au duka bila akaunti, kuhifadhi bidhaa, kupiga simu au kuandaa ujumbe wa WhatsApp. Kuingia kunahitajika kwa mazungumzo ndani ya app, oda na kuuza. Uthibitisho wa akaunti mpya unatumia barua pepe ileile ya tovuti.

[Mwonekano wa katalogi kwenye skrini ya 360 × 800](docs/catalog.png) unatumia bidhaa sita zilizochaguliwa kutoka kwenye database ya majaribio.

## Kujaribu APK kwa USB

Toleo la majaribio lenye neno `USB` kwenye jina linatumia `http://127.0.0.1:8000/api/v1/`. Tumia simu ya Android ya ARM64 yenye Android 7 au mpya zaidi. Unganisha simu kwa kebo ya data, washa USB debugging na ukubali kompyuta yako kwenye simu. Endesha amri hizi kwenye mzizi wa mradi wa Django.

```sh
adb reverse tcp:8000 tcp:8000
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Fungua APK kwenye simu au tumia terminal ya pili kuisakinisha kutoka kwenye mzizi wa mradi.

```sh
adb install -r mobile/build/app/outputs/flutter-apk/UConnect-1.0.0-USB-arm64.apk
```

Acha seva ikiendelea na kebo ikiwa imeunganishwa. Rudia `adb reverse` baada ya kuunganisha simu upya. Matendo kama kuchapisha, kuagiza na kutuma ujumbe yanabadilisha data kwenye seva uliyowasha. Tumia akaunti na bidhaa za majaribio. Viungo vya bidhaa vinavyoshirikiwa kutoka seva ya ndani vinafanya kazi kwenye vifaa vilivyounganishwa nayo pekee.

## Kujenga kutoka msimbo

Flutter 3.50.4 na Dart 3.14.4 zimetumika kwa toleo hili. Kwa mazingira mapya, andaa database, makundi ya bidhaa, faili za media na mipangilio ya barua pepe ya Django. API hii haina migration mpya. Kutoka kwenye mzizi wa mradi, kagua API na uendeshe app kwenye emulator ya Android.

```sh
.venv/bin/python manage.py test mobile_api
cd mobile
flutter pub get
flutter analyze
flutter test
flutter run --dart-define=API_BASE=http://10.0.2.2:8000/api/v1/
```

Kwa simu iliyounganishwa kwa USB tumia `http://127.0.0.1:8000/api/v1/` pamoja na `adb reverse`. Kwa seva ya kawaida tumia HTTPS. Badilisha anwani wakati wa kujenga ikiwa unatumia domain tofauti.

```sh
flutter build apk --release --target-platform android-arm64 --dart-define=API_BASE=https://uconnect.edusphere.co.tz/api/v1/
```

Kabla ya kutoa app kwa umma, sanidi ufunguo wa kusaini wa mradi badala ya ufunguo wa majaribio. Hakikisha seva ina API, picha za bidhaa, HTTPS na mipangilio ya production ya Django. Toleo la kawaida linatumia anwani ya HTTPS iliyo kwenye amri hapo juu.

## API v1

Tumia njia zifuatazo baada ya `/api/v1/`. Anza na `GET session/`, hifadhi cookies za Django na utume `X-CSRFToken` na `Origin` kwenye kila POST. Sasisha token unapopokea `csrf` mpya. Majibu ya orodha yana `results`, pamoja na `next` kwa kurasa zinazofuata.

| Njia | Kazi |
| --- | --- |
| GET session/, GET categories/ | Akaunti, hifadhi, CSRF na aina za bidhaa |
| POST users/login/, users/register/, users/verify-otp/, users/resend-otp/, users/logout/ | Kuingia, kusajili, kuthibitisha barua pepe na kutoka |
| GET item/, item/{id}/ | Bidhaa na maelezo yake. Tafuta kwa q, area, category, sort na page |
| GET shops/, shops/{seller_id}/ | Maduka na bidhaa za kila muuzaji |
| GET au POST saved/, POST saved/{id}/ | Kusoma au kubadili hifadhi kwa item na save |
| GET au POST business/manage/, POST business/sell/ | Bidhaa za muuzaji. Picha hutumwa kwa multipart kwenye media_files. Tuma previous wakati wa kuhariri |
| POST business/manage/{id}/sale/ | Kurekodi mauzo ya simu au WhatsApp kwa quantity na previous |
| GET chat/inbox/, GET au POST chat/{user_id}/ | Mazungumzo kwa before au after. Tuma body na item inapohitajika |
| POST chat/deal/{id}/sold/ | Kurekodi mauzo yaliyokubaliwa kwenye ujumbe |
| POST checkout/, GET au POST orders/, GET orders/seller/ | Oda za mnunuzi au muuzaji. Tuma item, price, quantity, method, place, name na phone |
| POST orders/{id}/, POST orders/{id}/cancel/ | Tuma action yenye cancel, decline, confirmed, ready au cash_received |

Oda inapunguza bidhaa zilizopo. Kufuta oda halali kunarudisha idadi mara moja. Muuzaji athibitishe kupokea pesa kupitia oda husika. Kwa bidhaa iliyonunuliwa bila oda tumia njia moja ya kurekodi mauzo. Hakuna malipo ya mtandaoni.
