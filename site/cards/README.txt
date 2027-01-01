Card prices, standalone web app. Everything it needs is in this folder; put the folder on any https web address.
It asks api.tcgdex.net (card list, raw prices, no key) and www.pokeinvest.io (sold prices raw and graded, the owner's own key, typed in the app and kept on that phone).
Exchange rates to ringgit come from api.frankfurter.dev, or open.er-api.com (Exchange Rate API) if that fails. Seller prices typed or read from a screenshot stay on the phone.
reader-worker.js, reader.wasm, reader.json and reader.bin find the card and read the number on a card on the phone. They were trained on made-up number strips and on numbers cut from the owner's own screenshots, which are not in this folder.
ocr/ is Tesseract (Apache 2.0), used only for screenshots. The font is Cabin (OFL). Pokemon names come from the npm package "pokemon" (MIT, Copyright Sindre Sorhus).
My cards (history and saved cards) is kept in the browser on that phone, in IndexedDB "card-prices". A backup is a JSON file the owner saves.
The card list (number, name, set, picture address) comes from TCGdex once and is kept in IndexedDB "card-index"; only new sets are fetched after that.
