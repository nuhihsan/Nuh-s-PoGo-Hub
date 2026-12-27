Card prices, standalone web app. Everything it needs is in this folder; put the folder on any https web address.
It asks api.tcgdex.net (card list, raw prices, no key) and www.pokeinvest.io (sold prices raw and graded, the owner's own key, typed in the app and kept on that phone).
Exchange rates to ringgit come from api.frankfurter.dev, or open.er-api.com (Exchange Rate API) if that fails. Seller prices typed or read from a screenshot stay on the phone.
reader-worker.js, reader.json and reader.bin read the number on a card on the phone. They were trained on made-up number strips only.
ocr/ is Tesseract (Apache 2.0), used only for screenshots. The font is Cabin (OFL). Pokemon names come from the npm package "pokemon" (MIT, Copyright Sindre Sorhus).
