# Similar software

AddaxAI Connect is not the best tool for every project. The tools on this page are made by people who know camera traps well, and each of them is the right choice for some teams. This page says what each one is good at, so you can pick the tool that fits your work.

Checked in December 2026. Is something wrong or missing? [Open an issue](https://github.com/PetervanLunteren/AddaxAI-Connect/issues).

## At a glance

| Tool | Who runs it | Cost | Code |
|---|---|---|---|
| AddaxAI Connect | You, on your own server, or the [hosted service](hosted-service.md) | Free | Open source (MIT) |
| [SPARROW](#sparrow) | Microsoft runs Studio, you run the unit | Free, you buy the parts of the unit | Unit open source (MIT), Studio not public |
| [Animl](#animl) | The Nature Conservancy | Free for non-commercial and academic use | Public, for non-commercial use |
| [Trap Tracker](#trap-tracker) | You, on your own computer | Free for non-commercial use | Public, for non-commercial use |
| [wpsWatch](#wpswatch) | Wildlife Protection Solutions | Ask them | Not public |
| [Animal Detect](#animal-detect) | Animal Detect, in the EU | Paid, per year | Not public |
| [AI for Wildlife Monitoring](#ai-for-wildlife-monitoring) | You | Free | Open source (MIT) |
| [Agouti](#tools-for-photos-you-collect-yourself) | Wageningen University | Free for academic and non-profit use | Not public |
| [TrapTagger](#tools-for-photos-you-collect-yourself) | WildEye Conservation, or you | Free | Open source (Apache 2.0) |
| [Wildlife Insights](#tools-for-photos-you-collect-yourself) | Wildlife Insights, on Google Cloud | Free for many users, paid for some organisations | Not public, its AI model is open source |
| [TRAPPER](#tools-for-photos-you-collect-yourself) | You, on your own server | Free | Open source (GPLv3) |
| [AddaxAI](#tools-for-photos-you-collect-yourself) | You, on your own computer | Free | Open source (MIT) |

## Tools for connected cameras

These tools take in photos while the camera is in the field, as AddaxAI Connect does.

### SPARROW

[SPARROW](https://github.com/microsoft/SPARROW) is made by Microsoft's AI for Good Lab. A SPARROW unit is a solar box in the field that runs the AI itself and sends its results over Starlink, so it works where there is no mobile network at all. [SPARROW Studio](https://www.sparrowstudio.azure.com/about) is the web platform. It also takes photos from cameras by email or FTPS, sends email alerts per species, and handles sound recordings and drone video. Choose SPARROW for remote places without a network, or when you also record sound or fly drones. The two work together too: AddaxAI Connect can [receive photos from SPARROW units](cameras/sparrow.md).

### Animl

[Animl](https://docs.animl.camera/welcome-to-animl) is made by The Nature Conservancy. It takes photos by email from several cellular camera brands, from Buckeye radio cameras through a base station, and from Reconyx. You set rules for which AI model runs and when an email alert goes out. Choose Animl when you use Buckeye or Reconyx cameras, or when you'd rather not run a server.

### Trap Tracker

[Trap Tracker](https://traptracker.co.uk/) is the successor of Conservation AI, made by the Conservation AI Research Group at Liverpool John Moores University. It has two apps that run on your own computer. The desktop app processes photos and videos you collected. The [real-time app](https://github.com/traptracker-ai/traptracker-realtime-camera) reads the emails your cameras send, names the species with the group's own models or with MegaDetector and DeepFaune, and emails an alert. Choose Trap Tracker when you want everything on your own computer, without a server.

### wpsWatch

[wpsWatch](https://www.wildlifeprotectionsolutions.org/our-work/wpswatch) is made by Wildlife Protection Solutions. It brings photos from camera traps, thermal cameras and security cameras together with animal identifications, alerts and equipment checks, and it connects with EarthRanger and Gundi. Their team helps to plan the installation and trains the people who use it. Choose wpsWatch for a protected area that wants help in the field along with the software.

### Animal Detect

[Animal Detect](https://www.animaldetect.com/) is a company in Denmark. You upload photos and videos in the browser, or connect cameras that send by email or FTP. It combines MegaDetector, SpeciesNet and DeepFaune with its own models, which also suggest sex, age and behaviour, and it exports to Camtrap DP. Choose Animal Detect when you want a hosted service in the EU and no IT work.

### AI for Wildlife Monitoring

[AI for Wildlife Monitoring](https://github.com/ratsakatika/camera-traps) is a script from the University of Cambridge and Fundația Conservation Carpathia. It reads the emails of 4G cameras, runs MegaDetector and DeepFaune, and posts to a Telegram group. Choose it when a Telegram alert is what you need and you're comfortable running a Python script.

## Tools for photos you collect yourself

Is most of your work photos from memory cards? Then one of these platforms is likely a better fit than AddaxAI Connect. They are strong in checking, data standards and analysis.

[Agouti](https://agouti.eu) is an initiative of Wageningen University and the Research Institute for Nature and Forest (INBO). It is made for surveys where many people check photos, and it can publish your data to GBIF. [TrapTagger](https://wildeyeconservation.org/traptagger/) by WildEye Conservation recognises individual animals by their coat and has analysis built in. [Wildlife Insights](https://www.wildlifeinsights.org) makes your data part of a worldwide collection that others can learn from. [TRAPPER](https://gitlab.com/trapper-project/trapper) by the Open Science Conservation Fund is made for research archives, with photos and video, citizen science and the Camtrap DP standard.

Do you work alone, or do you want everything on your own computer? [AddaxAI](https://addaxdatascience.com/addaxai/), from the maker of AddaxAI Connect, is a desktop app that runs the AI, lets you verify the labels and exports the results. [Timelapse](https://timelapse.ucalgary.ca/) from the University of Calgary is another desktop app.

## Other kinds of tools

Some systems run the AI in the field. [TrailGuard AI](https://www.nightjar.tech) and [Instant Detect](https://www.hack-the-planet.io/products/instant-detect/) have it inside the camera, and a SPARROW unit runs it in a box next to the cameras. Instant Detect and SPARROW also reach places without a mobile network, by satellite. Makers of cellular cameras have their own apps with alerts for their cameras, such as [Reconyx Connect](https://reconyx.com/app-connect).
