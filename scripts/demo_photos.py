"""
The photos of the demo projects (scripts/demo_projects.py).

Real camera trap photos from public data sets on LILA BC (https://lila.science),
several per species, with a box per animal as MegaDetector found it:
normalised [x_min, y_min, width, height]. A photo with more than one box
shows a group. The photos under "empty" show no animal. The demo fetches
each photo once and keeps a smaller copy.

Every set used here is released under the Community Data License Agreement,
permissive variant (CDLA-Permissive). With thanks to the people who made and
shared them:

NL: All four sets are released on LILA BC under the Community Data License Agreement, permissive variant (CDLA-Permissive 1.0), which asks to keep the licence notice and credit the source: Missouri Camera Traps (Zhang et al. 2016, https://lila.science/datasets/missouricameratraps), ENA24-detection (Yousif et al. 2019, https://lila.science/datasets/ena24detection), Trail Camera Images of New Zealand Animals (https://lila.science/datasets/nz-trailcams) and WSU Lynx (Thornton et al. 2026, https://lila.science/datasets/wsu-lynx). Each set's page asks to cite its manuscript or name the set when the data is used.

AU: UNSW Predators (LILA BC, https://lila.science/datasets/unsw-predators/): Community Data License Agreement, permissive variant (CDLA-Permissive); no fixed attribution text, credit the Myall Lakes Dingo/Dapin Project (Brendan Alting, UNSW) via LILA BC.

ZA: Snapshot Kruger, Snapshot Karoo and Snapshot Kgalagadi (Snapshot Safari, via LILA BC) are released under the Community Data License Agreement, permissive variant (CDLA-Permissive-1.0, https://cdla.io/permissive-1-0/); no fixed citation is required, credit the Snapshot Safari project and LILA BC, see https://lila.science/datasets/snapshot-kruger, https://lila.science/datasets/snapshot-karoo and https://lila.science/datasets/snapshot-kgalagadi. Bounding boxes come from the MegaDetector v5a results on https://lila.science/megadetector-results-for-camera-trap-datasets/.
"""

NL_PHOTOS = {
    "roe_deer": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ77011/SEQ77011_IMG_0003.JPG", "source": "Missouri Camera Traps", "boxes": [[0.7954, 0.4342, 0.2016, 0.4296]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ75631/SEQ75631_IMG_0003.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3095, 0.3561, 0.3681, 0.3691]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ80430/SEQ80430_IMG_0006.JPG", "source": "Missouri Camera Traps", "boxes": [[0.5146, 0.3548, 0.2753, 0.373]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ80480/SEQ80480_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.2924, 0.5833, 0.3388, 0.3613]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ79460/SEQ79460_IMG_0035.JPG", "source": "Missouri Camera Traps", "boxes": [[0.143, 0.4016, 0.3037, 0.3118]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ77147/SEQ77147_IMG_0008.JPG", "source": "Missouri Camera Traps", "boxes": [[0.6064, 0.4095, 0.2426, 0.3476]]},
    ],
    "fox": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/3254.jpg", "source": "ENA24", "boxes": [[0.812, 0.7076, 0.1855, 0.2695]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.60-Red_Fox/SEQ75704/SEQ75704_IMG_0007.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3159, 0.5709, 0.372, 0.2037]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.60-Red_Fox/SEQ81302/SEQ81302_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1103, 0.5468, 0.2822, 0.1516]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/3604.jpg", "source": "ENA24", "boxes": [[0.3735, 0.5214, 0.4824, 0.4309]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/3643.jpg", "source": "ENA24", "boxes": [[0.0308, 0.6692, 0.6079, 0.3092]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.60-Red_Fox/SEQ79856/SEQ79856_IMG_0009.JPG", "source": "Missouri Camera Traps", "boxes": [[0.4223, 0.5123, 0.3203, 0.2011]]},
    ],
    "wild_boar": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ80320/SEQ80320_IMG_0003.JPG", "source": "Missouri Camera Traps", "boxes": [[0.5395, 0.5039, 0.3129, 0.2832]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ80416/SEQ80416_IMG_0004.JPG", "source": "Missouri Camera Traps", "boxes": [[0.2304, 0.5455, 0.2822, 0.3359]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ75710/SEQ75710_IMG_0010.JPG", "source": "Missouri Camera Traps", "boxes": [[0.0908, 0.4674, 0.436, 0.3313]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ77098/SEQ77098_IMG_0038.JPG", "source": "Missouri Camera Traps", "boxes": [[0.2368, 0.5149, 0.1562, 0.3476]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ83244/SEQ83244_IMG_0005.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3525, 0.4589, 0.2651, 0.2096]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ76311/SEQ76311_IMG_0009.JPG", "source": "Missouri Camera Traps", "boxes": [[0.5703, 0.5572, 0.2714, 0.3164]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ76374/SEQ76374_IMG_0022.JPG", "source": "Missouri Camera Traps", "boxes": [[0.8105, 0.5429, 0.1464, 0.1686], [0.4453, 0.3554, 0.4428, 0.3509]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ80611/SEQ80611_IMG_0009.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3876, 0.5813, 0.3193, 0.3066], [0.1152, 0.3222, 0.6323, 0.4029]]},
    ],
    "red_deer": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ76971/SEQ76971_IMG_0005.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3339, 0.218, 0.2514, 0.3632]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ80185/SEQ80185_IMG_0005.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3857, 0.1373, 0.3544, 0.4817]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ76953/SEQ76953_IMG_0054.JPG", "source": "Missouri Camera Traps", "boxes": [[0.0938, 0.3554, 0.2739, 0.3242]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ80162/SEQ80162_IMG_0027.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1362, 0.3287, 0.25, 0.3489]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ77022/SEQ77022_IMG_0019.JPG", "source": "Missouri Camera Traps", "boxes": [[0.4716, 0.5136, 0.3623, 0.2766]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ80556/SEQ80556_IMG_0004.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1166, 0.4466, 0.3657, 0.2675]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ80505/SEQ80505_IMG_0031.JPG", "source": "Missouri Camera Traps", "boxes": [[0.3002, 0.399, 0.1088, 0.1549], [0.4819, 0.3971, 0.3242, 0.2786]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.57-Red_Deer/SEQ77271/SEQ77271_IMG_0013.JPG", "source": "Missouri Camera Traps", "boxes": [[0.8222, 0.4739, 0.1752, 0.1549], [0.2241, 0.3789, 0.1362, 0.1972], [0.4096, 0.4029, 0.1215, 0.1601], [0.5405, 0.3424, 0.1137, 0.2259]]},
    ],
    "lagomorph": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ76872/SEQ76872_IMG_0001.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1337, 0.5026, 0.2075, 0.2669]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ77155/SEQ77155_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.4687, 0.47, 0.2421, 0.3359]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ80804/SEQ80804_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1347, 0.5553, 0.1826, 0.235]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ83213/SEQ83213_IMG_0005.JPG", "source": "Missouri Camera Traps", "boxes": [[0.4677, 0.429, 0.2778, 0.539]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ79517/SEQ79517_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.29, 0.5865, 0.1059, 0.3248]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ75992/SEQ75992_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.2705, 0.5273, 0.2714, 0.2903]]},
    ],
    "fallow_deer": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/201215155008024b7481.jpg", "source": "NZ Trailcams", "boxes": [[0.2827, 0.1989, 0.3943, 0.6294]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/0104152041061266L203.jpg", "source": "NZ Trailcams", "boxes": [[0.3694, 0.0972, 0.6078, 0.7704]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/10111509084212669963.jpg", "source": "NZ Trailcams", "boxes": [[0.0806, 0.4799, 0.2202, 0.4779]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/0104150416121266L203.jpg", "source": "NZ Trailcams", "boxes": [[0.0006, 0.0413, 0.6482, 0.9146]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/19101518483012669961.jpg", "source": "NZ Trailcams", "boxes": [[0.2833, 0, 0.306, 0.6413]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/30101515480812669962.jpg", "source": "NZ Trailcams", "boxes": [[0.692, 0.3194, 0.3079, 0.5649]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/171215193424024b7483.jpg", "source": "NZ Trailcams", "boxes": [[0.4408, 0.0004, 0.3563, 0.562], [0.6305, 0.261, 0.2138, 0.4276]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/WLG/deer/171215193248024b7481.jpg", "source": "NZ Trailcams", "boxes": [[0.8134, 0.0956, 0.1179, 0.2561], [0.549, 0.2066, 0.1559, 0.5494]]},
    ],
    "mouflon": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.56-Mouflon/SEQ77308/SEQ77308_IMG_0002.JPG", "source": "Missouri Camera Traps", "boxes": [[0.5488, 0.4042, 0.2524, 0.263]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.56-Mouflon/SEQ80819/SEQ80819_IMG_0067.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1689, 0.2766, 0.2661, 0.3092]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.56-Mouflon/SEQ79688/SEQ79688_IMG_0020.JPG", "source": "Missouri Camera Traps", "boxes": [[0.1186, 0.233, 0.3969, 0.6132]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.56-Mouflon/SEQ80792/SEQ80792_IMG_0010.JPG", "source": "Missouri Camera Traps", "boxes": [[0.5185, 0.3886, 0.1767, 0.1881], [0.291, 0.4082, 0.1669, 0.1653]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.56-Mouflon/SEQ77307/SEQ77307_IMG_0006.JPG", "source": "Missouri Camera Traps", "boxes": [[0.7534, 0.4661, 0.1552, 0.123], [0.0771, 0.4785, 0.1611, 0.1393]]},
    ],
    "bird": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/EFD/blackbird/945639F4-E3E7-4DF3-B76A-14BED0434A08.JPG", "source": "NZ Trailcams", "boxes": [[0.6852, 0.3557, 0.2808, 0.2613]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/AIV/blackbird/3724299F-2788-4350-BCEE-0A048E525A1C_000009.jpg", "source": "NZ Trailcams", "boxes": [[0.2351, 0.4444, 0.1898, 0.2708]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/8275.jpg", "source": "ENA24", "boxes": [[0.2604, 0.4092, 0.2135, 0.2425]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/EFH/thrush/42B39BC9-D96B-4984-9A87-AAE7F208C525.JPG", "source": "NZ Trailcams", "boxes": [[0.3452, 0.1655, 0.2514, 0.4554]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/AHO/thrush/427193ae-fee5-4518-af44-4362f2fef1b3.JPG", "source": "NZ Trailcams", "boxes": [[0.1309, 0.4404, 0.1692, 0.3584]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/7893.jpg", "source": "ENA24", "boxes": [[0.1108, 0.6289, 0.186, 0.2441]]},
    ],
    "mustelid": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/FGA/ferret/4291A607-1863-4736-88C8-D2AF68467C8A.JPG", "source": "NZ Trailcams", "boxes": [[0.4442, 0.3738, 0.3148, 0.5054]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/EFD/stoat/DC815D36-3528-4680-ADD4-8E2145634126.JPG", "source": "NZ Trailcams", "boxes": [[0.5301, 0.5618, 0.359, 0.3563]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/LR2/ferret/4f1054f7-c4af-45d7-a43a-ce21a11a7733.JPG", "source": "NZ Trailcams", "boxes": [[0.133, 0.2018, 0.4575, 0.4736]]},
    ],
    "wolf": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/wsu-lynx/Lynx2016_2017_RawCameraData/Cell23Camera3/IMG_0471.JPG", "source": "WSU Lynx", "boxes": [[0.7385, 0.5249, 0.2432, 0.2648]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/wsu-lynx/Lynx2016_2017_RawCameraData/Cell32Camera2K/IMG_0794.JPG", "source": "WSU Lynx", "boxes": [[0.438, 0.3861, 0.3354, 0.3296]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/wsu-lynx/Lynx2016_2017_RawCameraData/Cell59Camera2K/EK000097%20%282%29.JPG", "source": "WSU Lynx", "boxes": [[0.3124, 0.3954, 0.3026, 0.2136]]},
    ],
    "hedgehog": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/TGH/hedgehog/80b1a143-8b47-4c99-8494-cf70cd4d17da.JPG", "source": "NZ Trailcams", "boxes": [[0.1816, 0.6529, 0.1513, 0.2421]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/LR1/hedgehog/e3f32725-00b2-45f7-b434-42d70fda80cc.JPG", "source": "NZ Trailcams", "boxes": [[0.15, 0.1375, 0.1955, 0.3495]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/EBR/hedgehog/A04EBE9C-30F9-4FAF-A451-71834F7233B2.JPG", "source": "NZ Trailcams", "boxes": [[0.1741, 0.472, 0.2697, 0.496]]},
    ],
    "squirrel": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/474.jpg", "source": "ENA24", "boxes": [[0.3784, 0.7044, 0.2675, 0.2005]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/671.jpg", "source": "ENA24", "boxes": [[0.2587, 0.4667, 0.1977, 0.4296]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/147.jpg", "source": "ENA24", "boxes": [[0.6593, 0.6138, 0.1473, 0.3157]]},
    ],
    "cat": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/6891.jpg", "source": "ENA24", "boxes": [[0.4863, 0.4772, 0.2304, 0.1542]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/6701.jpg", "source": "ENA24", "boxes": [[0.7124, 0.7968, 0.2143, 0.1614]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/6973.jpg", "source": "ENA24", "boxes": [[0.0594, 0.4703, 0.2635, 0.275]]},
    ],
    "dog": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/5245.jpg", "source": "ENA24", "boxes": [[0.289, 0.1833, 0.3453, 0.5]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/5780.jpg", "source": "ENA24", "boxes": [[0.1215, 0.2897, 0.2875, 0.5143]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/ena24/images/5431.jpg", "source": "ENA24", "boxes": [[0.4421, 0.3814, 0.4687, 0.5888]]},
    ],
    "empty": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.58-Roe_Deer/SEQ76685/SEQ76685_IMG_0007.JPG", "source": "Missouri Camera Traps"},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.63-European_Hare/SEQ76872/SEQ76872_IMG_0009.JPG", "source": "Missouri Camera Traps"},
        {"url": "https://storage.googleapis.com/public-datasets-lila/missouricameratraps/images/Set1/1.59-Wild_Boar/SEQ76394/SEQ76394_IMG_0028.JPG", "source": "Missouri Camera Traps"},
    ],
}

AU_PHOTOS = {
    "dingo": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS26/CamA/PS26__CamA__2023-03-23__13-38-46%282%29.JPG", "source": "UNSW Predators", "boxes": [[0.558, 0.424, 0.237, 0.259]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS19/CamA/PS19__CamA__2023-02-01__08-13-36%283%29.JPG", "source": "UNSW Predators", "boxes": [[0.198, 0.512, 0.242, 0.271]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS19/CamA/PS19__CamA__2023-03-31__02-02-02%283%29.JPG", "source": "UNSW Predators", "boxes": [[0.382, 0.486, 0.247, 0.298]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS24/CamA/PS24__CamA__2023-02-16__21-11-34%285%29.JPG", "source": "UNSW Predators", "boxes": [[0.333, 0.326, 0.292, 0.363]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS11/CamA/PS11__CamA__2023-02-08__15-38-40%282%29.JPG", "source": "UNSW Predators", "boxes": [[0.275, 0.327, 0.239, 0.308]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS17/CamA/PS17__CamA__2023-01-31__09-13-40%282%29.JPG", "source": "UNSW Predators", "boxes": [[0.43, 0.515, 0.292, 0.219]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/PSML2023-06/PS21/CamB/PS21__CamB__2023-05-29__07-47-15%2821%29.JPG", "source": "UNSW Predators", "boxes": [[0.375, 0.376, 0.162, 0.596], [0.024, 0.44, 0.23, 0.53]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS20/CamA/PS20__CamA__2023-02-24__20-39-13%2816%29.JPG", "source": "UNSW Predators", "boxes": [[0.25, 0.264, 0.336, 0.467], [0.605, 0.29, 0.262, 0.378]]},
    ],
    "red_fox": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q12/Q12__2022-12-26__01-34-22%2814%29.JPG", "source": "UNSW Predators", "boxes": [[0.047, 0.246, 0.546, 0.723]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q11/Q11__2023-02-02__00-35-05%2812%29.JPG", "source": "UNSW Predators", "boxes": [[0.082, 0.283, 0.532, 0.596]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q22/Q22__2022-02-03__23-27-34%2813%29.JPG", "source": "UNSW Predators", "boxes": [[0.358, 0.106, 0.285, 0.409]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS12/CamB/PS12__CamB__2023-03-16__01-05-14%283%29.JPG", "source": "UNSW Predators", "boxes": [[0.181, 0.494, 0.547, 0.331]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/PSML2023-06/PS18/CamA/PS18__CamA__2023-05-29__05-23-07%284%29.JPG", "source": "UNSW Predators", "boxes": [[0.33, 0.521, 0.339, 0.45]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS6/CamB/PS6__CamB__2023-02-06__22-15-08%282%29.JPG", "source": "UNSW Predators", "boxes": [[0.696, 0.346, 0.284, 0.247]]},
    ],
    "quoll_sp": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q20/Q20__2023-02-17__06-02-13%2823%29.JPG", "source": "UNSW Predators", "boxes": [[0.344, 0.372, 0.565, 0.477]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q26/Q26__2022-12-22__17-35-37%285%29.JPG", "source": "UNSW Predators", "boxes": [[0.226, 0.393, 0.162, 0.526]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q8/Q8__2023-02-09__04-19-27%2811%29.JPG", "source": "UNSW Predators", "boxes": [[0.435, 0.385, 0.28, 0.29]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q17/Q17__2023-01-14__23-39-40%2818%29.JPG", "source": "UNSW Predators", "boxes": [[0.238, 0.167, 0.493, 0.214]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q31/Q31__2023-01-02__04-46-03%285%29.JPG", "source": "UNSW Predators", "boxes": [[0.368, 0.365, 0.304, 0.222]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q10/Q10__2023-02-06__16-51-33%289%29.JPG", "source": "UNSW Predators", "boxes": [[0.16, 0.462, 0.309, 0.266]]},
    ],
    "lace_goanna": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q20/Q20__2023-01-27__11-08-37%282%29.JPG", "source": "UNSW Predators", "boxes": [[0.243, 0.432, 0.336, 0.457]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q9/Q9__2023-02-26__12-03-25%2816%29.JPG", "source": "UNSW Predators", "boxes": [[0.185, 0.282, 0.687, 0.256]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q11/Q11__2022-12-13__12-43-31%2814%29.JPG", "source": "UNSW Predators", "boxes": [[0.33, 0.513, 0.46, 0.376]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q17/Q17__2023-01-12__10-47-15%2828%29.JPG", "source": "UNSW Predators", "boxes": [[0.337, 0.387, 0.288, 0.412]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q27/Q27__2023-01-28__13-55-27%2822%29.JPG", "source": "UNSW Predators", "boxes": [[0.02, 0.38, 0.349, 0.469]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q36/Q36__2023-01-26__11-15-38%2854%29.JPG", "source": "UNSW Predators", "boxes": [[0.463, 0.221, 0.365, 0.253]]},
    ],
    "brushtail_possum_sp": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q34/Q34__2023-01-14__01-47-26%2810%29.JPG", "source": "UNSW Predators", "boxes": [[0.174, 0.449, 0.377, 0.519]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q3/Q3__2022-12-25__04-31-53%2812%29.JPG", "source": "UNSW Predators", "boxes": [[0.715, 0.241, 0.232, 0.436]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q39/Q39__2023-01-10__01-32-06%285%29.JPG", "source": "UNSW Predators", "boxes": [[0.746, 0.103, 0.206, 0.531]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q18/Q18__2023-01-19__02-28-30%2811%29.JPG", "source": "UNSW Predators", "boxes": [[0.371, 0.401, 0.299, 0.47]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q24/Q24__2023-03-06__01-40-41%283%29.JPG", "source": "UNSW Predators", "boxes": [[0.023, 0.396, 0.445, 0.327]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q16/Q16__2022-12-21__20-38-22%2810%29.JPG", "source": "UNSW Predators", "boxes": [[0.434, 0.179, 0.345, 0.267]]},
    ],
    "empty": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/Q33/Q33__2023-02-06__02-38-42%2870%29.JPG", "source": "UNSW Predators"},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS27/CamB/PS27__CamB__2022-12-13__12-03-08%283%29.JPG", "source": "UNSW Predators"},
        {"url": "https://storage.googleapis.com/public-datasets-lila/unsw-predators/images/BrendanAltingMLDP2023Images/PS13/CamA/PS13__CamA__2023-01-24__10-48-45%282%29.JPG", "source": "UNSW Predators"},
    ],
}

ZA_PHOTOS = {
    "lion": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/D01/D01_R1/KAR_S1_D01_R1_IMAG0281.JPG", "source": "Snapshot Karoo", "boxes": [[0.3626, 0.35, 0.4027, 0.4029]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/29/29_R1/KRU_S1_29_R1_IMAG0101.JPG", "source": "Snapshot Kruger", "boxes": [[0.5605, 0.535, 0.434, 0.2935]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/D01/D01_R1/KAR_S1_D01_R1_IMAG0357.JPG", "source": "Snapshot Karoo", "boxes": [[0.6033, 0.391, 0.2766, 0.3529]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/29/29_R1/KRU_S1_29_R1_IMAG0102.JPG", "source": "Snapshot Kruger", "boxes": [[0.3544, 0.5841, 0.3026, 0.2298], [0.0811, 0.5425, 0.3074, 0.1587], [0.8057, 0.4899, 0.194, 0.2006]]},
    ],
    "leopard": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/19/19_R1/KRU_S1_19_R1_IMAG0117.JPG", "source": "Snapshot Kruger", "boxes": [[0.1985, 0.4213, 0.3125, 0.2048]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/7/7_R1/KRU_S1_7_R1_IMAG0149.JPG", "source": "Snapshot Kruger", "boxes": [[0.822, 0.5927, 0.1776, 0.2341]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/A05/A05_R1/KGA_S1_A05_R1_IMAG0546.JPG", "source": "Snapshot Kgalagadi", "boxes": [[0.7623, 0.442, 0.135, 0.1319]]},
    ],
    "african elephant": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/5/5_R1/KRU_S1_5_R1_IMAG0251.JPG", "source": "Snapshot Kruger", "boxes": [[0.4309, 0.1068, 0.4868, 0.4528]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/29/29_R1/KRU_S1_29_R1_IMAG0017.JPG", "source": "Snapshot Kruger", "boxes": [[0.2016, 0.3182, 0.3165, 0.3082]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/10/10_R1/KRU_S1_10_R1_IMAG0016.JPG", "source": "Snapshot Kruger", "boxes": [[0.5056, 0.0764, 0.2038, 0.4962]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/13/13_R1/KRU_S1_13_R1_IMAG0055.JPG", "source": "Snapshot Kruger", "boxes": [[0.407, 0.0003, 0.5417, 0.8188]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/49/49_R1/KRU_S1_49_R1_IMAG0127.JPG", "source": "Snapshot Kruger", "boxes": [[0.762, 0.0759, 0.2014, 0.4019]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/20/20_R1/KRU_S1_20_R1_IMAG0094.JPG", "source": "Snapshot Kruger", "boxes": [[0.6253, 0.0003, 0.2874, 0.5698]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/19/19_R1/KRU_S1_19_R1_IMAG0136.JPG", "source": "Snapshot Kruger", "boxes": [[0.2498, 0.0718, 0.181, 0.5166], [0.5939, 0.1605, 0.1706, 0.5219]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/45/45_R1/KRU_S1_45_R1_IMAG0954.JPG", "source": "Snapshot Kruger", "boxes": [[0, 0, 0.3177, 0.6565], [0.3707, 0.1426, 0.2074, 0.3119], [0.8183, 0.0728, 0.1451, 0.3213]]},
    ],
    "plains zebra": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/1/1_R1/KRU_S1_1_R1_IMAG0060.JPG", "source": "Snapshot Kruger", "boxes": [[0.0957, 0.2472, 0.4107, 0.3661]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/11/11_R1/KRU_S1_11_R1_IMAG0246.JPG", "source": "Snapshot Kruger", "boxes": [[0.0755, 0.0333, 0.7996, 0.631]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/34/34_R1/KRU_S1_34_R1_IMAG0176.JPG", "source": "Snapshot Kruger", "boxes": [[0.5207, 0.193, 0.3262, 0.5017]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/44/44_R1/KRU_S1_44_R1_IMAG0054.JPG", "source": "Snapshot Kruger", "boxes": [[0.1465, 0.0436, 0.3753, 0.4667]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/20/20_R1/KRU_S1_20_R1_IMAG0078.JPG", "source": "Snapshot Kruger", "boxes": [[0.5904, 0.1575, 0.2371, 0.5221]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/30/30_R1/KRU_S1_30_R1_IMAG0016.JPG", "source": "Snapshot Kruger", "boxes": [[0.1162, 0.3087, 0.3724, 0.3167]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/6/6_R1/KRU_S1_6_R1_IMAG0124.JPG", "source": "Snapshot Kruger", "boxes": [[0.717, 0.3865, 0.125, 0.2263], [0.8503, 0.3828, 0.0736, 0.1927]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/1/1_R1/KRU_S1_1_R1_IMAG0071.JPG", "source": "Snapshot Kruger", "boxes": [[0, 0.2321, 0.2243, 0.3273], [0.3489, 0.3135, 0.227, 0.2757], [0.846, 0.344, 0.1537, 0.2643]]},
    ],
    "giraffe": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/7/7_R1/KRU_S1_7_R1_IMAG0394.JPG", "source": "Snapshot Kruger", "boxes": [[0.5737, 0.0003, 0.3057, 0.6602]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/34/34_R1/KRU_S1_34_R1_IMAG0060.JPG", "source": "Snapshot Kruger", "boxes": [[0.5574, 0.0005, 0.2327, 0.4931]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/9/9_R1/KRU_S1_9_R1_IMAG0079.JPG", "source": "Snapshot Kruger", "boxes": [[0.2843, 0.0585, 0.3049, 0.5161]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/22/22_R1/KRU_S1_22_R1_IMAG0051.JPG", "source": "Snapshot Kruger", "boxes": [[0.1789, 0.0003, 0.1956, 0.5907]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/6/6_R1/KRU_S1_6_R1_IMAG0013.JPG", "source": "Snapshot Kruger", "boxes": [[0.5852, 0, 0.2335, 0.5781]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/35/35_R1/KRU_S1_35_R1_IMAG0090.JPG", "source": "Snapshot Kruger", "boxes": [[0.3022, 0, 0.1882, 0.8185]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/34/34_R1/KRU_S1_34_R1_IMAG0210.JPG", "source": "Snapshot Kruger", "boxes": [[0.4072, 0.129, 0.1009, 0.3535], [0.1925, 0.315, 0.1036, 0.1859]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/22/22_R1/KRU_S1_22_R1_IMAG0090.JPG", "source": "Snapshot Kruger", "boxes": [[0.2055, 0.3775, 0.0819, 0.1607], [0.2818, 0.2127, 0.0938, 0.3661], [0.4211, 0, 0.2713, 0.6799]]},
    ],
    "greater kudu": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/B03/B03_R1/KAR_S1_B03_R1_IMAG1680.JPG", "source": "Snapshot Karoo", "boxes": [[0.3645, 0.0005, 0.5914, 0.8489]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/1/1_R1/KRU_S1_1_R1_IMAG0115.JPG", "source": "Snapshot Kruger", "boxes": [[0.3128, 0.067, 0.4536, 0.6791]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/E01/E01_R1/KAR_S1_E01_R1_IMAG0192.JPG", "source": "Snapshot Karoo", "boxes": [[0.0714, 0.1415, 0.309, 0.4905]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/C02/C02_R1/KAR_S1_C02_R1_IMAG0937.JPG", "source": "Snapshot Karoo", "boxes": [[0.0278, 0.0715, 0.5489, 0.5465]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/1/1_R1/KRU_S1_1_R1_IMAG0062.JPG", "source": "Snapshot Kruger", "boxes": [[0.1902, 0, 0.5201, 0.7142]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/29/29_R1/KRU_S1_29_R1_IMAG0107.JPG", "source": "Snapshot Kruger", "boxes": [[0.1383, 0.2487, 0.3138, 0.448]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/D01/D01_R1/KAR_S1_D01_R1_IMAG0004.JPG", "source": "Snapshot Karoo", "boxes": [[0.6682, 0.171, 0.2993, 0.6035], [0.3765, 0.3255, 0.1327, 0.4045]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/7/7_R1/KRU_S1_7_R1_IMAG0106.JPG", "source": "Snapshot Kruger", "boxes": [[0.0872, 0.3314, 0.1333, 0.2323], [0.6832, 0.4488, 0.148, 0.2006], [0.2354, 0.3719, 0.1527, 0.1965]]},
    ],
    "impala": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/45/45_R1/KRU_S1_45_R1_IMAG0945.JPG", "source": "Snapshot Kruger", "boxes": [[0.0905, 0.1958, 0.3373, 0.4498]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/42/42_R1/KRU_S1_42_R1_IMAG0062.JPG", "source": "Snapshot Kruger", "boxes": [[0.0388, 0.2222, 0.6381, 0.7114]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/20/20_R1/KRU_S1_20_R1_IMAG0105.JPG", "source": "Snapshot Kruger", "boxes": [[0.2259, 0.1822, 0.1989, 0.4808]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/12/12_R1/KRU_S1_12_R1_IMAG0025.JPG", "source": "Snapshot Kruger", "boxes": [[0.1432, 0.507, 0.4359, 0.4594]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/17/17_R1/KRU_S1_17_R1_IMAG0092.JPG", "source": "Snapshot Kruger", "boxes": [[0.4759, 0.0882, 0.2216, 0.7358]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/41/41_R1/KRU_S1_41_R1_IMAG0051.JPG", "source": "Snapshot Kruger", "boxes": [[0.0345, 0.2973, 0.3891, 0.5259]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/22/22_R1/KRU_S1_22_R1_IMAG0109.JPG", "source": "Snapshot Kruger", "boxes": [[0, 0.445, 0.2713, 0.3298], [0.7835, 0.5476, 0.2162, 0.4014]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/7/7_R1/KRU_S1_7_R1_IMAG0344.JPG", "source": "Snapshot Kruger", "boxes": [[0.0229, 0.414, 0.1956, 0.1968], [0.3301, 0.4564, 0.1816, 0.1789], [0.5993, 0.5, 0.2065, 0.1905]]},
    ],
    "common warthog": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/11/11_R1/KRU_S1_11_R1_IMAG0064.JPG", "source": "Snapshot Kruger", "boxes": [[0.2494, 0.4894, 0.4503, 0.4264]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/45/45_R1/KRU_S1_45_R1_IMAG0955.JPG", "source": "Snapshot Kruger", "boxes": [[0.092, 0.4281, 0.3126, 0.3361]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/48/48_R1/KRU_S1_48_R1_IMAG0087.JPG", "source": "Snapshot Kruger", "boxes": [[0.0569, 0.4909, 0.4704, 0.476]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/23/23_R1/KRU_S1_23_R1_IMAG0080.JPG", "source": "Snapshot Kruger", "boxes": [[0.3837, 0.6139, 0.1809, 0.1895]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/41/41_R1/KRU_S1_41_R1_IMAG0022.JPG", "source": "Snapshot Kruger", "boxes": [[0.1459, 0.3787, 0.2206, 0.1479]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/11/11_R1/KRU_S1_11_R1_IMAG0070.JPG", "source": "Snapshot Kruger", "boxes": [[0.1779, 0.4785, 0.189, 0.165]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/41/41_R1/KRU_S1_41_R1_IMAG0017.JPG", "source": "Snapshot Kruger", "boxes": [[0.0413, 0.3944, 0.1997, 0.1333], [0.7265, 0.378, 0.1624, 0.125]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/45/45_R1/KRU_S1_45_R1_IMAG0939.JPG", "source": "Snapshot Kruger", "boxes": [[0.0311, 0.6887, 0.4054, 0.2782], [0.8487, 0.4871, 0.1512, 0.2316]]},
    ],
    "chacma baboon": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/B01/B01_R1/KAR_S1_B01_R1_IMAG0089.JPG", "source": "Snapshot Karoo", "boxes": [[0.4741, 0.403, 0.3861, 0.5649]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/D04/D04_R1/KAR_S1_D04_R1_IMAG0817.JPG", "source": "Snapshot Karoo", "boxes": [[0.3491, 0.5345, 0.2172, 0.34]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/49/49_R1/KRU_S1_49_R1_IMAG0265.JPG", "source": "Snapshot Kruger", "boxes": [[0.5089, 0.3724, 0.227, 0.2361]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/B03/B03_R1/KAR_S1_B03_R1_IMAG0299.JPG", "source": "Snapshot Karoo", "boxes": [[0.3105, 0.4774, 0.3256, 0.4535]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/B02/B02_R1/KAR_S1_B02_R1_IMAG1038.JPG", "source": "Snapshot Karoo", "boxes": [[0.368, 0.371, 0.3391, 0.4004]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/C02/C02_R1/KAR_S1_C02_R1_IMAG0052.JPG", "source": "Snapshot Karoo", "boxes": [[0.3946, 0.427, 0.3661, 0.4354]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/B02/B02_R1/KAR_S1_B02_R1_IMAG0206.JPG", "source": "Snapshot Karoo", "boxes": [[0.6979, 0.3824, 0.1863, 0.4505], [0.4679, 0.2649, 0.1628, 0.2754]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/B03/B03_R1/KAR_S1_B03_R1_IMAG0077.JPG", "source": "Snapshot Karoo", "boxes": [[0.8765, 0.4394, 0.1234, 0.133], [0.7129, 0.438, 0.1662, 0.2635]]},
    ],
    "spotted hyaena": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/30/30_R1/KRU_S1_30_R1_IMAG0027.JPG", "source": "Snapshot Kruger", "boxes": [[0.1242, 0.4455, 0.2754, 0.2283]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/17/17_R1/KRU_S1_17_R1_IMAG0016.JPG", "source": "Snapshot Kruger", "boxes": [[0.6411, 0.3729, 0.1979, 0.5325]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/B04/B04_R1/KGA_S1_B04_R1_IMAG0169.JPG", "source": "Snapshot Kgalagadi", "boxes": [[0.4814, 0.4109, 0.2523, 0.2605]]},
    ],
    "blue wildebeest": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/20/20_R1/KRU_S1_20_R1_IMAG0065.JPG", "source": "Snapshot Kruger", "boxes": [[0.6861, 0.2064, 0.242, 0.3964]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/22/22_R1/KRU_S1_22_R1_IMAG0036.JPG", "source": "Snapshot Kruger", "boxes": [[0.5764, 0.4138, 0.2131, 0.2905]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/A07/A07_R1/KGA_S1_A07_R1_IMAG0040.JPG", "source": "Snapshot Kgalagadi", "boxes": [[0.3607, 0.1199, 0.1844, 0.4575]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/22/22_R1/KRU_S1_22_R1_IMAG0139.JPG", "source": "Snapshot Kruger", "boxes": [[0.5446, 0.4591, 0.203, 0.2512]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/A06/A06_R1/KGA_S1_A06_R1_IMAG0250.JPG", "source": "Snapshot Kgalagadi", "boxes": [[0.5721, 0.367, 0.1932, 0.1819]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/19/19_R1/KRU_S1_19_R1_IMAG0152.JPG", "source": "Snapshot Kruger", "boxes": [[0.38, 0.2898, 0.2963, 0.4475]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/A07/A07_R1/KGA_S1_A07_R1_IMAG0039.JPG", "source": "Snapshot Kgalagadi", "boxes": [[0.7442, 0.137, 0.0571, 0.1535], [0.1419, 0.061, 0.2974, 0.642]]},
    ],
    "black-backed jackal": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/E03/E03_R1/KAR_S1_E03_R1_IMAG0094.JPG", "source": "Snapshot Karoo", "boxes": [[0.2187, 0.6404, 0.3152, 0.3264]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/B03/B03_R1/KGA_S1_B03_R1_IMAG0044.JPG", "source": "Snapshot Kgalagadi", "boxes": [[0.3919, 0.47, 0.2253, 0.2339]]},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/F02/F02_R1/KAR_S1_F02_R1_IMAG1013.JPG", "source": "Snapshot Karoo", "boxes": [[0.4672, 0.3599, 0.2727, 0.268]]},
    ],
    "empty": [
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KRU/KRU_public/KRU_S1/3/3_R1/KRU_S1_3_R1_IMAG1721.JPG", "source": "Snapshot Kruger"},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KGA/KGA_public/KGA_S1/A06/A06_R1/KGA_S1_A06_R1_IMAG0217.JPG", "source": "Snapshot Kgalagadi"},
        {"url": "https://storage.googleapis.com/public-datasets-lila/snapshot-safari/KAR/KAR_public/KAR_S1/F02/F02_R1/KAR_S1_F02_R1_IMAG4305.JPG", "source": "Snapshot Karoo"},
    ],
}
