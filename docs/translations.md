# Languages

The app is available in English, Dutch, Spanish, French, German, Japanese, simplified Chinese and Brazilian Portuguese.

## Choose your language

The app starts in the language the server admin picked for the server. For another one, click the circle with your letter in the top right, open Account and pick your language. It only changes for you, other users keep their own. Exports and some error messages stay in English. This documentation is in English too, but your browser can translate it for you.

## Species names

Species names are set for the whole project, not per user, so everyone in a project talks about the same animal. They come with the AI model, so the model decides which languages there are. With DeepFaune, a project admin can choose French or Dutch at Species names in the project settings. With SpeciesNet you write the names yourself in the label list, in any language you like, see [SpeciesNet setup](speciesnet-setup.md). The other models only have their own names for now, but [a language can be added](#ask-for-a-new-language).

## Help out your fellow speakers

I don't speak most of these languages, so an AI did the translating. You may find words that nobody in the field would use. If you do, please tell me, and everyone who uses the app in your language is helped.

The best place to start is the [glossary](https://github.com/PetervanLunteren/AddaxAI-Connect/blob/main/glossary.csv). It's one table with about 100 words, such as deployment and trap-day, and a column per language. All texts are based on it, so one better word there improves the whole app. After that, every wrong sentence is welcome too. Send me what it says now, what it should say, and a screenshot if you can.

Want to go through a whole language? [All texts of the app](https://github.com/PetervanLunteren/AddaxAI-Connect/tree/main/services/frontend/src/locales) are on GitHub, with one folder per language. The English is in the folder `en`, with the same names in front of each text. Change only the text, and leave everything between `{{ }}` and `< >` as it is.

Email [peter@addaxdatascience.com](mailto:peter@addaxdatascience.com), or [open an issue](https://github.com/PetervanLunteren/AddaxAI-Connect/issues) or send a pull request on GitHub.

## Ask for a new language

Email me. I can add a language to the app when someone who speaks it wants to check the glossary. The same goes for the species names of a model: I can add a language when someone wants to check the names.
