# Changelog

## 3.15.76

The drop question is now answered right in the HTML summary: copy the ready message, pick the pole the field team names, and the status and remarks appear at once. A saved answer is picked up from Downloads on the next run. The check rules are unchanged.

## 3.15.75

New drop direction check: homes whose nearest pole serves another block while the pole of their own block is beyond the 50 m limit are listed as a question for the field team, with a ready-to-send message. The answers go into a KONFIRMASI_DROP text file in the cluster folder, and a home confirmed to be served from a pole beyond the limit is rejected. The check for home points that are not on a building is more careful. Hazy satellite images are no longer judged, a reject needs an image taken within the last 18 months, a note one within 24 months, and points left unjudged are counted in the report. A Funnel file is recognised by its contents whatever its name. Other rules are unchanged.

## 3.15.74

Neighbouring clusters that share the same name are now told apart by their cluster ID, so homes inside the other cluster are reported. The planned home count is read whatever the letter case of its column, and a city file named 'Boundary <city>' is recognised by its contents, with or without a date. Other rules are unchanged.

## 3.15.73

New check: home points that are not on a building. A point is listed only when two independent sources agree: the building footprints show nothing near it, and satellite imagery shows vegetation or a road surface there. Houses missing from the footprint map, clouds and bare ground are not flagged. It is a reject reason only when no building is within 10 m, that whole circle is vegetation and the image is at most 3 years old (its date is shown); weaker cases are notes. Other rules are unchanged.

## 3.15.72

Old designs found near a cluster can now be compared automatically: when the team has set up its endorsement lookup in the reference folder, Seranta finds the as-built KMZ of each old design by its ID, reads the homes in it and checks them for duplicates. Whatever cannot be proven stays a finding, with the reason. Nothing changes for teams without that setting. New daily Funnel and Design Lite files are also prepared faster; the data read is identical.

## 3.15.71

A home whose every pole within the drop limit is across a wide secondary road (OSM secondary, at least 10 m between the buildings on both sides) is now a reject reason too, like main roads since 3.15.51 (HP_DROP_MENYEBERANG_JALAN_BESAR). The mapped road axis can be off by several metres, so the side of each pole is checked against building footprints; without footprints it is only a note. Village (tertiary) roads are not judged. Other rules unchanged.

## 3.15.70

Team design archive on Google Drive: when two design folders in one place have exactly the same name, both are now read (before, one of them was skipped). Detection rules are unchanged.

## 3.15.69

Team design archive on Google Drive is always read in its latest state: nearby design folders are listed again at every check and files whose content was replaced in place are detected and read again. Design folders without a numeric cluster ID, designs inside grouping or year folders and files in subfolders are now found; a newer UPDATE/REV subfolder is used, an 'Old Ver' subfolder never replaces the current files. Seranta Web can read the same Drive folder directly from its link. Detection rules are unchanged.

## 3.15.68

Team design archive: the cluster's city is also taken from the HPDB CITY column (already checked against FINDIM), so clusters whose folder and HPDB names carry no city are matched too. A city folder spelled slightly differently (for example 'LHOKSUMAWE' for Kota Lhokseumawe) is recognised when no exact name matches. Detection rules are unchanged.

## 3.15.67

Faster first check of a city from the team design archive (Drive link or zip): each design KMZ is downloaded once (it was fetched again when copying nearby designs), spreadsheets that the HPDB picker never uses (for example Splice Plan when the folder has exactly one HPDB file) are not copied, and up to 16 files are downloaded at a time. The designs compared and all results are unchanged.

## 3.15.66

Team design archive without a local copy: a link to the shared Google Drive design folder, written once in ARSIP_DESAIN.txt in the reference folder, is opened directly (no sign-in; the folder must be shared by link). Only the cluster's city is used: the location of each design is taken from its KMZ once, and only designs within 2 km are copied to this computer, then compared with the same rules (homepass duplicates only); later checks copy only new or changed files and use the last copy when offline. A zip downloaded from Drive (city or whole archive) placed in the reference folder or its ARSIP_DESAIN subfolder is read the same way, which is how Seranta Web uses the archive. Other rules unchanged.

## 3.15.65

Team design archive: the shared design folder (Google Drive folder 'FTTH IOH' with <CITY>\<ID>_<name> folders holding the APD KMZ and the design HPDB, found automatically under Google Drive for desktop, a mirrored or downloaded copy, or a path listed in ARSIP_DESAIN.txt in the reference folder) is now compared for duplicate homepasses. Design folders of the same city within 2 km are read with the same reader and pairing rules as neighbouring clusters (homepass duplicates only) and are kept in a local index, so each design folder is read once and again only when its files change; once compared, that older design no longer counts as 'not compared'. Other rules unchanged.

## 3.15.64

When the HPDB coordinates are not this cluster's location (almost no HPDB row has a KMZ homepass partner and the HPDB points lie more than 500 m from the KMZ homepass points, e.g. coordinates copied from another cluster), the location checks - own service boundary and its status, homepasses outside the service boundary, existing FDTs for colocation and older Design Lite designs - now use the KMZ homepass points (the survey location) instead of the wrong HPDB location. The HPDB coordinate findings themselves are unchanged. An APD design KMZ (file name '<ID>_APD...kmz', with an HP folder) placed in the reference folder, in its APD/DESAIN subfolder or in the folder holding the cluster folder is now compared for duplicate homepasses, with the same pairing rules as the HP archive; once compared, that older design no longer counts as 'not compared'. Other rules unchanged.

## 3.15.63

QGIS window layout only: long option and checkbox texts in the Survey QC and HPDB check windows no longer widen the window past the screen, so the "..." folder/file buttons stay visible (full text in the tooltip and the option list). Parameters, results and all rules unchanged.

## 3.15.62

An older design in Design Lite (another cluster ID) whose cable runs within 15 m of 3 or more homepasses of this cluster, while that design's homepasses have not been compared (not a neighbouring folder, not in the homepass archive), is now a REJECT reason (HP_DEKAT_DESAIN_LAMA, check 4) instead of an UNVERIFIED note: the same homes may be submitted twice. Put that design's strand next to the cluster folder and run again; when no homes are double the finding disappears. Other rules unchanged.

## 3.15.61

Shared team reference folder (OneDrive / Google Drive): every computer now writes its own ARSIP_HP_CLUSTER_<computer>.json and COLO_RENCANA_<computer>.csv and reads every computer's files in the folder (also older single files and sync conflict copies), so a cluster checked on one laptop is compared on every other laptop and nobody's records are overwritten; per cluster the newest record wins. A new computer finds the synced team folder by itself. When there is nothing to compare with (no neighbouring cluster folders, no homepass archive and no Design Lite), check 4 says UNVERIFIED instead of OK. Detection rules unchanged.

## 3.15.60

Homes recorded in two clusters are found more reliably. (1) A row of 3 or more homes, each within 3 m of a home in a neighbouring cluster, is now a reject (HP_DUPLIKAT_LINTAS_CLUSTER) even when the house numbers are blank; a single nearby point stays a note. (2) Each checked cluster's homepasses are kept in ARSIP_HP_CLUSTER.json in your reference folder (never published), so a cluster checked later is compared with clusters checked earlier even when they are not in the same folder. (3) When the cable of an older design in Design Lite (another cluster ID) runs within 15 m of 3 or more of this cluster's homes but that design's homes were not compared, check 4 no longer says OK: it lists the cluster IDs (with the strand link from a saved Salesforce page when available) so you can download that strand and run again. This list is not a reject. Other checks unchanged.

## 3.15.59

Two data contradictions are now reasons to reject. (1) A home placed more than 1 m inside a 'NO SPACE' (empty land) polygon that the surveyor drew in the BOUNDARY folder (HP_DI_AREA_NO_SPACE); homes within 1 m of its edge stay a warning. (2) A pole recorded twice in the KMZ (same point or within 1 m, often with two heights), which doubles the pole count in the BOQ (TIANG_DUPLIKAT_KMZ). Other checks unchanged.

## 3.15.58

Two gaps closed from the latest reviews. (1) A cluster whose homes lie in no service boundary (Funnel) at all is now a reason to reject (CLUSTER_LUAR_FUNNEL); before, only check 5 was marked and the cluster could still be approved. Check 6 now says the cluster has no Funnel instead of 'reference data not available'. (2) A lane or block with 5 or more homes whose drop cables run more than 30 m over other houses, with no pole or cable in the lane, is now a reason to reject (GANG_TANPA_TIANG, with suggested pole points); groups of 3-4 homes stay an important warning. The lane-pattern check now finds groups from 5 homes (was 8). Other checks unchanged.

## 3.15.57

Same checks and results as 3.15.56; two code lines in the Salesforce tools now carry the security-scanner notes the QGIS plugin repository asks for (no behaviour change).

## 3.15.56

Areas a cable must not cross are now all reasons to reject. (1) Inactive railway land (KAI passive) is a reject when it is still the property of a railway operator (KAI, KCIC/Whoosh, LRT, MRT, KRL, Railink ...), whether the rails are still there, removed, turned into a road or built over. Proof of ownership: the team obstacle data (Rel Non Aktif), a KAI asset file in the reference folder, or OpenStreetMap (railway operator, public line usage=main/branch/freight/spur/tourism, or rails still in place). A former line with no such proof, an old city tram, or another owner (power plant, developer) is a warning to check the land status; sugar-mill (lori) tracks stay a note. Before, a line whose rails were removed was only a warning. (2) A cable running 5 m or more through an area the vendor marked as having no permit in the BOUNDARY folder is a reject (homes and poles inside were already rejects); 'NO SPACE' empty land is unchanged. (3) Protected-forest polygons in the team obstacle data have enclaves (361 holes for villages and land that is not protected forest); holes are now read, so a route inside an enclave is no longer reported as entering the forest. The obstacle index is rebuilt once (1-2 minutes). (4) Restricted areas: a cable crossing, a new pole standing in, or a home inside a restricted area is a reject. Areas come from OpenStreetMap, bundled with Seranta (4,946 polygons: presidential palaces, parliament, military, police headquarters, prisons, embassies, airports, power plants, high-voltage substations, oil and gas depots, railway land, national parks and nature reserves), and from the team obstacle data (protected forest, industrial estates, military). Ordinary government offices, small police posts, distribution substations and mis-tagged schools are left out.

## 3.15.55

Drop length fix: a pole standing on the route line between two route vertices (already used to split pole-to-pole spans) is now also a starting point for the drop measurement. Before, the drop was measured from the pole at the end of that route piece, so homes served by the middle pole could be reported as more than 50 m away (case Tegal Pecabean RW 03: H00060 90.8 m from NP-03, really 52 m from NP-02; H00061-H00063 within 50 m). When the HPDB file name carries another cluster's ID, the ID line at the top of the remarks file and of the report now shows the ID of the cluster being checked instead of the wrong ID from the HPDB name. Findings and decisions are unchanged.

## 3.15.54

The HPDB file name must contain the Cluster ID of the cluster being checked (for example HPDB_2292634153_SLAWI WETAN RW 01_225HP.xlsx): a name without a Cluster ID, or with another cluster's ID, is a reject reason. The cluster being checked is taken from the cluster folder name, or from the KMZ name, KMZ document name and TSSR when the folder has no ID.

## 3.15.53

Team decision: two homes with the same survey label or house number but different coordinates (point moved) are an important warning, always named in the remarks, not a reject reason. Homes with the same coordinates and duplicate IDs stay reject reasons. A route crossing a former railway whose tracks were removed (OSM railway=abandoned or razed) is a check-the-imagery warning, not a reject reason; an inactive railway whose tracks are still in place (railway=disused, KAI asset files) stays a reject reason. Team obstacle data must match reality: a team inactive railway is a reject reason unless OpenStreetMap at that spot shows only a removed former railway (then a warning), and a planned toll road is an important warning until OpenStreetMap shows it operating or under construction. | 3.15.52: Team decision: a new pole on the carriageway or shoulder of a main road is now an important warning (always named in the remarks with coordinates and the rule), not a reject reason. Two homes with the same plain house number found only through the same-street extension (15 to 30 m apart) are a check-the-imagery warning, since house numbers repeat across RT/rows; same survey labels and house numbers within 15 m stay reject reasons. Drop cables crossing a main road and low cables over a main road stay reject reasons. | 3.15.51: Roads (standard 10): a new pole standing on the carriageway or shoulder of a main road (trunk/primary, 4+ lanes or 14+ m) is now a reject reason when a pole is inside the carriageway or two or more poles stand on the shoulder, or the route runs along the road body for 30 m or more (one shoulder pole only is a warning, since the mapped road axis can be off by 1-3 m); utilities belong outside the road body, more than 0.5 m from the pavement edge and 1 m from the shoulder (Pd T-13-2004-B, Permen PU 20/2010 art. 12-13). A home whose every pole within the drop limit is across a main road, toll road or active railway is a reject reason (drop cables must not cross main roads; crossings use distribution spans with 5 m clearance). A cable crossing a main road with estimated mid-span height below 4.7 m is a reject reason. Poles near toll roads and active railways are labelled ERROR in the standard 10 summary, matching the reject decision since 3.15.8. | 3.15.50: Salesforce task pages without exports: Seranta Home has a 'Paste Salesforce page' button (Ctrl+A, Ctrl+C on the task page, or a Win+Shift+S screenshot) that saves each task under SALESFORCE in the reference folder; screenshots placed in the reference, batch or cluster folder are also read. Screenshots are read with Tesseract 5 (shipped with Simpul, run as a separate process, never loaded into QGIS); the same reader and settings run in Seranta Web, so results are identical. Only the task whose Cluster ID Temporary matches the cluster being checked is used, so pages of other clusters in the same folder are ignored. A screenshot field that differs only by look-alike characters (O/0, I/1, S/5, B/8), punctuation or was not captured is a re-check warning (WARN_SALESFORCE_OCR_RAGU), never a reject; any other difference stays a REJECT as in 3.15.49; pasted text is compared exactly. 1 PIC: the report lists which sibling clusters still lack a Salesforce task and flags values that belong to a sibling cluster (possible swap). Without any Salesforce file the results are unchanged.

## 3.15.52

Team decision: a new pole on the carriageway or shoulder of a main road is now an important warning (always named in the remarks with coordinates and the rule), not a reject reason. Two homes with the same plain house number found only through the same-street extension (15 to 30 m apart) are a check-the-imagery warning, since house numbers repeat across RT/rows; same survey labels and house numbers within 15 m stay reject reasons. Drop cables crossing a main road and low cables over a main road stay reject reasons. | 3.15.51: Roads (standard 10): a new pole standing on the carriageway or shoulder of a main road (trunk/primary, 4+ lanes or 14+ m) is now a reject reason when a pole is inside the carriageway or two or more poles stand on the shoulder, or the route runs along the road body for 30 m or more (one shoulder pole only is a warning, since the mapped road axis can be off by 1-3 m); utilities belong outside the road body, more than 0.5 m from the pavement edge and 1 m from the shoulder (Pd T-13-2004-B, Permen PU 20/2010 art. 12-13). A home whose every pole within the drop limit is across a main road, toll road or active railway is a reject reason (drop cables must not cross main roads; crossings use distribution spans with 5 m clearance). A cable crossing a main road with estimated mid-span height below 4.7 m is a reject reason. Poles near toll roads and active railways are labelled ERROR in the standard 10 summary, matching the reject decision since 3.15.8. | 3.15.50: Salesforce task pages without exports: Seranta Home has a 'Paste Salesforce page' button (Ctrl+A, Ctrl+C on the task page, or a Win+Shift+S screenshot) that saves each task under SALESFORCE in the reference folder; screenshots placed in the reference, batch or cluster folder are also read. Screenshots are read with Tesseract 5 (shipped with Simpul, run as a separate process, never loaded into QGIS); the same reader and settings run in Seranta Web, so results are identical. Only the task whose Cluster ID Temporary matches the cluster being checked is used, so pages of other clusters in the same folder are ignored. A screenshot field that differs only by look-alike characters (O/0, I/1, S/5, B/8), punctuation or was not captured is a re-check warning (WARN_SALESFORCE_OCR_RAGU), never a reject; any other difference stays a REJECT as in 3.15.49; pasted text is compared exactly. 1 PIC: the report lists which sibling clusters still lack a Salesforce task and flags values that belong to a sibling cluster (possible swap). Without any Salesforce file the results are unchanged.

## 3.15.51

Roads (standard 10): a new pole standing on the carriageway or shoulder of a main road (trunk/primary, 4+ lanes or 14+ m) is now a reject reason when a pole is inside the carriageway or two or more poles stand on the shoulder, or the route runs along the road body for 30 m or more (one shoulder pole only is a warning, since the mapped road axis can be off by 1-3 m); utilities belong outside the road body, more than 0.5 m from the pavement edge and 1 m from the shoulder (Pd T-13-2004-B, Permen PU 20/2010 art. 12-13). A home whose every pole within the drop limit is across a main road, toll road or active railway is a reject reason (drop cables must not cross main roads; crossings use distribution spans with 5 m clearance). A cable crossing a main road with estimated mid-span height below 4.7 m is a reject reason. Poles near toll roads and active railways are labelled ERROR in the standard 10 summary, matching the reject decision since 3.15.8. | 3.15.50: Salesforce task pages without exports: Seranta Home has a 'Paste Salesforce page' button (Ctrl+A, Ctrl+C on the task page, or a Win+Shift+S screenshot) that saves each task under SALESFORCE in the reference folder; screenshots placed in the reference, batch or cluster folder are also read. Screenshots are read with Tesseract 5 (shipped with Simpul, run as a separate process, never loaded into QGIS); the same reader and settings run in Seranta Web, so results are identical. Only the task whose Cluster ID Temporary matches the cluster being checked is used, so pages of other clusters in the same folder are ignored. A screenshot field that differs only by look-alike characters (O/0, I/1, S/5, B/8), punctuation or was not captured is a re-check warning (WARN_SALESFORCE_OCR_RAGU), never a reject; any other difference stays a REJECT as in 3.15.49; pasted text is compared exactly. 1 PIC: the report lists which sibling clusters still lack a Salesforce task and flags values that belong to a sibling cluster (possible swap). Without any Salesforce file the results are unchanged.

## 3.15.50

Salesforce task pages without exports: Seranta Home has a 'Paste Salesforce page' button (Ctrl+A, Ctrl+C on the task page, or a Win+Shift+S screenshot) that saves each task under SALESFORCE in the reference folder; screenshots placed in the reference, batch or cluster folder are also read. Screenshots are read with Tesseract 5 (shipped with Simpul, run as a separate process, never loaded into QGIS); the same reader and settings run in Seranta Web, so results are identical. Only the task whose Cluster ID Temporary matches the cluster being checked is used, so pages of other clusters in the same folder are ignored. A screenshot field that differs only by look-alike characters (O/0, I/1, S/5, B/8), punctuation or was not captured is a re-check warning (WARN_SALESFORCE_OCR_RAGU), never a reject; any other difference stays a REJECT as in 3.15.49; pasted text is compared exactly. 1 PIC: the report lists which sibling clusters still lack a Salesforce task and flags values that belong to a sibling cluster (possible swap). Without any Salesforce file the results are unchanged.

## 3.15.49

Salesforce task check: the Salesforce report export (CSV/XLSX, or a saved .txt copy of the page) is compared with the cluster data - Cluster ID Temporary, Cluster Name, City, District, Village, Cluster ID LMS and Homepass count (= HPDB/KMZ; a recorded take-out from a TAKE OUT KMZ folder or a Remark is a note); any mismatch is a REJECT reason; batch/1 PIC runs get a CEK_SALESFORCE summary. Drop along the route: building footprints are used when they cover at least half of the cluster houses; the main footprint source is Overture Maps (OpenStreetMap + Microsoft + Google Open Buildings, about 3 s once per area), OpenStreetMap is the fallback; without footprints the finding is a manual-check warning, not a reject. Same results in QGIS, Simpul and Seranta Web: local roads (lanes/house access) now come from Overture Maps and inactive railways for all of Indonesia are bundled with Seranta, so these checks no longer depend on the Overpass servers. Faster first run: Funnel/Design Lite caches are prepared in the background when QGIS opens. Fix: a valid 'homepass over 50 m along the route' reject was silently removed by the street-drop rule withdrawn in 3.15.36; the result no longer depends on the local road data.

## 3.15.48

The drop length behind HP_JAUH_LEWAT_JALUR is now the shortest realistic pull from a pole that does not cross another building (OpenStreetMap building footprints): straight pole-to-house if free, else along the route to the best point and then diagonally to the house. Limit exactly 50 m (no 5 m margin) when footprints are available; without footprints the 3.15.47 rule stays (along-route > 55 m) and the report says so. Also used in 1 PIC joined networks. Footprints come from a local offline package first (under 1 s), then the Overpass cache/servers (at most 10 s, kept separate from the road/rail checks); an area whose servers failed is queued and, when the offline road .osm.pbf is installed, its building package is extracted in the QGIS background after the Survey QC window closes, so the next run there is exact without the servers. Fix: an Overpass server answering HTTP 200 with an error (e.g. client banned) was taken as empty data and cached, so road/gang checks silently ran without data; it now counts as refused, the next server is tried and such cache files are ignored.

## 3.15.47

A house whose drop measured along the surveyed route/access is over the limit (straight line <= 50 m, along the route > 55 m = 50 m + 5 m phone GPS error) is now a REJECT reason (HP_JAUH_LEWAT_JALUR, standard 1; was the warning WARN_HP_JAUH_LEWAT_JALUR). In a 1 PIC shared network the along-route distance is re-measured on the joined network (this cluster's and sibling clusters' routes and poles); a house within the limit from a sibling pole becomes a note (INFO_HP_AKSES_LEWAT_TIANG_SAUDARA). Detection threshold and all other rules unchanged.

## 3.15.46

1 PIC shared network: a sibling cluster pole now splits every pass of a cable route drawn back and forth (as already done for 'route without pole' gaps since 3.15.44); before, only the nearest pass was cut, so a pole at a corner of a doubled route was missed and a false NP-NP span > 60 m was reported (BITUNG 2547740355 72.3 m, 2547740356 147.5 m, 2547740357 78.0 m). No other rule changed.

## 3.15.45

BAKP whose file name has no BAKP keyword is now recognised from inside the PDF (compressed text and ToUnicode fonts are decoded, so 'Berita Acara Kesepakatan Perizinan' is found), from the cluster area name in the file name, and also when the file is named like another document (e.g. HPDB_*.pdf) but its PDF text carries the BAKP form title; such files become a BAKP candidate to confirm instead of 'BAKP not supplied'. No other rule changed.

## 3.15.44

1-PIC groups: a shared cable route span over 60 m that lies in a sibling cluster's BOUNDARY,

## 3.15.43

HTML report: every reject evidence line that cites coordinates now has its own Copy

## 3.15.42

Faster reference cache build for new daily Funnel/Design Lite files (Funnel EXISTING about

## 3.15.41

Administrative area of the HPDB is judged against FINDIM only. The Kemendagri reference is no

## 3.15.40

KMZ POLE check accepts a POLE that is a Document (globe icon in Google Earth, folder pasted

## 3.15.39

Seranta opens quickly again with a FINDIM Google Sheets link: the Home page only uses the

## 3.15.38

FINDIM can be read straight from its Google Sheets link: put a .url or .txt file with the

## 3.15.37

Faster first run with new reference data: the Funnel, Design Lite and Obstacle caches and road data are written with the fast JSON encoder (same file contents, results unchanged).

## 3.15.36

Homepass spreadsheet header follows the latest HP MANAGEMENT template: columns A-BK (63 columns). The new columns AP-BJ (NNI1_HOSTNAME to ONT_MAC_ADDRESS) are required and DWELLING_TYPE moves from AP to BK; a header that differs is rejected as before. Columns AK-BK only need the right header: their cells may be empty, "-" or filled. The HPDB repair tool now writes the 63-column layout with the header on row 1. The check "homepass facing a road without a pole (drop along the road > 50 m)" has been removed. POLE subfolders stay NP 6M / NP 7M / NP 9M / EP (exact spelling, any order, not all required). Other rules unchanged.

## 3.15.35

The OpenStreetMap road download no longer uses the maps.mail.ru Overpass mirror. On some laptops its certificate chain is not trusted by Windows, so QGIS stopped the QC with an "SSL Errors ... self-signed root certificate" dialog. Roads are taken from overpass-api.de and overpass.private.coffee (with the 30-day cache) as before. No QC rule changed.

## 3.15.34

KMZ files with a leftover Google Earth Pro tag whose namespace prefix is not declared (for example <ns2:link rel="app" ...>) are now read normally; before, the whole cluster failed with "unbound prefix" and was missing from the batch report. The survey content (homepasses, poles, routes, boundary) is read exactly as before. The batch HTML now names every cluster that could not be processed, with the reason, so none silently disappears. No QC rule changed.

## 3.15.33

The Word file you download now holds only the reject findings on one page, written in plain language so it can be passed on to designers or vendors. Per cluster: one page with every reject reason, its evidence, coordinates with a Google Maps link and a small map; the page tightens its layout as needed so it stays on one page. For a one-PIC design group (and for each group in a batch): one page for the whole group - the same problem found in several clusters is written once, with the evidence for each cluster, plus a status table that points each cluster to the problems it must fix; reviewer status changes and extra remarks are filled in when downloading. Standalone clusters in a batch get one page each. The full list of all findings (locations, Maps links, map pictures) is kept as a separate RINCIAN_TEMUAN.docx for reviewers. Word and Excel outputs no longer name the tool, its version or internal working files, and carry no author name. Pole-to-pole span: the reject limit is always > 60 m for every area; the old "strict local regulation" choice no longer makes 50-60 m spans a reject. A 50-60 m span is now a warning (not a reject reason) only for clusters whose HPDB city has a 50 m Perwal - Kota Yogyakarta, Kota Pekalongan (not Kab. Pekalongan) and Kota Tangerang Selatan; elsewhere it is not reported. The second choice of the span option warns 50-60 m for any area (for a city with its own 50 m rule) and never rejects. All other rules are unchanged.

## 3.15.32

Village (kelurahan) name check uses the official Kemendagri register as a tie-breaker - when the HPDB village name does not match FINDIM only by spelling, in the same district and city (KARANGPAWITAN, Karawang: FINDIM writes 'Karawangpawitan'), Seranta no longer matches it to a same-named village in another regency (Karangpawitan, Ciamis) and reports 'wrong city and district'. If the HPDB spelling equals the official Kemendagri name, the area is accepted and a note says the FINDIM spelling needs correcting (not a reject reason); if FINDIM and Kemendagri agree, the HPDB spelling is the error and the finding names the correct spelling. The Kemendagri register (Kepmendagri 300.2.2-2138/2025, cahyadsn/wilayah, MIT) now ships with the plugin, so the official fallback also works in Simpul and without a WILAYAH_KEMENDAGRI file in the reference folder.

## 3.15.31

HP outside the Funnel because only the HPDB coordinate moved - when the KMZ point of the same house (same house number) is inside the Funnel and only the HPDB coordinate falls outside, the finding is now HP_LUAR_FUNNEL_HPDB ('HPDB coordinate outside the Funnel, KMZ point inside: copy the KMZ coordinate into the HPDB') instead of 'homepass outside the funnel', with a line from the HPDB point to the KMZ point on the map. It is still a reject, but the fix is the HPDB coordinate, not moving the house. The separate 'HP shifted' finding for the same row is folded into it (one root cause, one finding).

## 3.15.30

Helpful tools are back in the reports - page 1 of the Word report stays the one-page list of reject reasons, now with the coordinates and a Google Maps link of each mapped reason; from page 2 an appendix again holds the full QC as before 3.15.29 (summary per rule, every finding with lat/lon, Google Maps link, map picture and a reviewer note field). In the HTML report each reject reason has its coordinates with a Copy coordinates button, satellite / Earth 3D links and a link to the finding, and the full detail (Coordinates, Copy link, Copy picture, Source data buttons) is open by default. The interactive findings map (satellite / street map / offline) shows again right in the report, and the report header again has the severity filter buttons, the rule track and the design profile.

## 3.15.29

Reports for designers - the Word report is now ONE page with only the reject reasons (the same reasons as the remarks decision, no new judgement), each with the specific problem, evidence (finding ID, data, coordinates, small map) and the fix; the HTML report opens with the same summary and keeps the full reviewer detail folded below. HPDB Check & Fix is merged into Survey QC: when the HPDB breaks the template or FINDIM, the corrected HPDB is written to INPUT\HPDB_PERBAIKAN (the vendor file is not changed); the separate tool is no longer shown on the home page. Boundary folder recognition: misspelled folder names with doubled or missing letters ('Boundarry', 'Boundry', 'Boudary', 'Boundaries') are recognised; when no boundary folder is recognised at all, the boundary polygon is found by its content (the polygon that holds the KMZ homepasses) and a note names the folder for the reviewer, instead of a false 'KMZ without BOUNDARY' reject. The corrected HPDB is written without openpyxl (fixes a QGIS crash after the full Survey QC run).

## 3.15.28

New check HPDB_SHEET_TIDAK_SESUAI - the homepass sheet must be named 'HP MANAGEMENT' or 'HPDB' (case and extra spaces ignored); any other name is a reject, in Survey QC and in HPDB Check & Fix. HPDB Check & Fix now writes header differences as "'written' seharusnya 'expected'".

## 3.15.27

Fix false positive in HPDB_KOORDINAT_TERGESER - a house number with a block (HPDB block 'A', number '18') that sits on the KMZ point 'A-18' is now the same house, instead of being compared with the survey point '?-18' and reported as shifted.

## 3.15.26

New check HPDB_KOORDINAT_SALINAN_CLUSTER_LAIN - HPDB coordinates copied from another cluster's HPDB with the labels changed are reported as one root cause (reject), instead of dozens of homepasses outside the boundary and far from poles; the RT/RW check no longer uses the funnel picked from copied coordinates.

## 3.15.25

Qt6 compatibility - the map window uses the scoped enum QFrame.Shape.NoFrame (clears the Qt6 check); no change in behaviour.

## 3.15.24

Code quality - renamed an ambiguous one-letter variable in the map window (flake8 E741); no change in behaviour.

## 3.15.23

New REJECT rule HPDB_ISI_DI_LUAR_TABEL in Survey QC and the HPDB check: any filled cell in a column without a header (working notes such as "ok" / "Nooook" or house labels left next to the HPDB table) is reported with its columns, rows and examples; rows that hold only coordinates below the table are reported there too and are no longer counted as homepasses. New REJECT rule HPDB_KOORDINAT_TERGESER: an HPDB row whose coordinate sits on the KMZ point of another house while its own labelled KMZ point is elsewhere (coordinate column pasted shifted or doubled) - explains "duplicate coordinates" that do not show in Google Earth. The HPDB check also flags coordinate-only rows and consecutive rows with identical coordinates.

## 3.15.22

"Seranta Home" button in the HPDB check and Survey QC windows and in the findings navigator, to go back to Seranta Home and continue with the next study (Home never opens by itself). Seranta Home refreshed: gradient header with version and official-release badges, step cards with input hints, Segoe UI fonts, and an "About Seranta" panel (version, author, integrity, release key, licence, online verification) shown directly on Home next to the reference data status.

## 3.15.21

One simple entry point - the menu and toolbar now hold only "Seranta" (Seranta Home) with three studies: HPDB check, Survey QC and the findings navigator; no window opens by itself when QGIS starts. Seranta Home redesigned (cards, clear Indonesian descriptions, compact reference data status). HPDB check now takes the same inputs as Survey QC: one cluster folder, a parent folder with many clusters, one .zip/.rar/.7z with one or many clusters, or a folder of archives (extracted automatically). HPDB check: fixed "No such file or directory" on long Google Drive folder names (Windows 260-character limit) - shorter output folder and long-path support. Area names (kelurahan to province) that are not written exactly as in FINDIM are a REJECT again, with a per-column explanation. When a kelurahan is not in FINDIM, the official Kemendagri area list (Kepmendagri 300.2.2-2138/2025, file WILAYAH_KEMENDAGRI_*.sql in the reference folder) is used as the backup reference; FINDIM stays the main reference.

## 3.15.20

Area check HPDB vs FINDIM is now one strict check (always on, no longer waiting for the template option): kelurahan, kecamatan, city and province (columns AC-AF) must be written exactly as in FINDIM, also when the FINDIM final columns are empty (then taken from the descriptive columns, e.g. 'Manembo-nembo Atas' -> 'MANEMBO-NEMBO ATAS', 'Kota Bitung' -> 'KOTA BITUNG'); a different spelling is a WARNING that explains each column (what is written, what FINDIM says, and the difference: hyphen, space, dot, KOTA/KAB. prefix, letter case or spelling) and shows in standard 3. A house more than 50 m from the cluster's own poles but within 50 m of a pole on the route of another cluster (different funnel) is now covered by that cluster (note, not a reject). Seranta app -Seranta now also runs as its own desktop application (Windows; macOS and Linux launchers included), with its own window, icon, settings and automatic updates, without opening QGIS. QGIS LTR is used only as the GIS library in the background, so the analysis is exactly the same as in the plugin (same algorithms, same task runner; tested byte-identical results). The app has pages Home, 1. HPDB check, 2. Survey QC, 3. Map & findings (satellite/OSM base map, layer panel, findings navigator), History, Updates and About; forms show the main fields first with advanced settings folded. Settings are kept apart from QGIS; on first start the reference folder, HPDB template, base map and proxy are copied from the QGIS profile. Updates: the app checks the latest GitHub release at start (at most once per 20 hours), and installs it with one click only after the SHA-256 and the digital signature (checked with the public key already installed, version must match) are verified; modified or unsigned packages are refused and the previous version can be restored. Install from Seranta Home (Seranta app (standalone)...) or with the installers PASANG_SERANTA.bat / pasang_seranta_mac.command / pasang_seranta_linux.sh, which install QGIS LTR when missing and the latest signed release. The QGIS plugin itself is unchanged.

## 3.15.19

New Seranta Home window (first in the menu and toolbar): the QC steps in order, the status of the reference data (folder, FINDIM file and its age, HPDB template, Funnel, Design Lite, offline roads) with buttons to set them, the rule book (reasons for reject) and release verification. New tool HPDB Check & Fix (template + FINDIM): seconds per cluster without KMZ; checks HPDB headers and red mandatory cells against template HP MANAGEMENT, area names written exactly as the official list (FINDIM final columns, or the area list inside the HPDB template when FINDIM is empty), cluster ID in OLT CLUSTER, homepass count vs folder name, house-number column; and writes a corrected HPDB in the exact template layout (header row 2, 42 columns A-AP) into the subfolder _HPDB_SESUAI_TEMPLATE, changing only values that are certain (old column names, NON HOME to NON-HOME, JL/GG, area names, column M by the template formula) and marking cells that need a person in red; the vendor's file is never changed; HTML and Excel report of every changed cell. Area names must be identical to FINDIM: with the strict template standard, village/district/city/province written differently from the FINDIM final columns (e.g. SERANG instead of KOTA SERANG) is a reject reason; when the FINDIM final columns are empty it is a note. City and regency of the same name are no longer confused (Kota Bogor vs Kabupaten Bogor, nine villages share a name). Also:new FINDIM 'OLT CLUSTER IOH' rows that only have the cluster ID and name (no OLT column yet) are read again, so these clusters are no longer reported as missing from FINDIM. Long gangs without poles are now detected from the homepass pattern, also where the OSM street check proposed only one pole (new housing estates: poles only at gang mouths) -> important note in remarks with proposed mid-gang poles; three noisy warnings demoted to info (span 50-60 m, HP far from survey route, cluster ID not yet in FINDIM) after an audit of 26 real clusters.

## 3.15.18

strict HPDB template (HP MANAGEMENT headers A-AP exact, mandatory cells C/T/X/AC-AJ, postal code = FINDIM) and KMZ POLE subfolders NP 6M/NP 7M/NP 9M/EP - reject if different (advanced option to switch off).

## 3.15.17

Overlapping funnels: a homepass that lies inside its own cluster's funnel and also inside the active funnel of another cluster (the two funnels of the reference data overlap there) is now a warning to make sure the house is not submitted twice and to have the funnel data tidied, no longer a reject reason; the vendor cannot fix the funnel data. A homepass that lies only in another cluster's funnel, or in a built area (RFS DONE), is still a reject reason.

## 3.15.16

Fewer files to open by hand. The HTML report has a new button 'Buka di Google Earth' that opens one Google Earth file holding the funnels around the cluster from the latest existing-city and new-city funnel files (built areas, extensions and rejected funnels in their own colours, with group, status and planned homepasses), the cluster KMZ itself with its original folders and styles (in a one-PIC group also the KMZ of every sibling cluster), and, unticked, the complete funnel files and the QC findings. Also, when the results are loaded in QGIS, each cluster group now also shows the service boundaries (funnels) around the cluster from the latest existing-city and new-city funnel files, including RFS EXTENSION, with existing city, new city, built areas (RFS DONE) and extensions drawn in different colours and the source file and date in the layer name, and the content of the cluster KMZ itself (points, lines and polygons with their names and folders; homepasses, poles and cable routes in different colours). This works for single clusters and one-PIC groups alike. Display only: findings, remarks and reports are unchanged.

## 3.15.15

One-PIC designs drawn untidily are read better: a homepass that lies in another cluster's funnel (data of a neighbouring cluster mixed into this one) is judged against the whole one-PIC network, so it is no longer reported as more than 50 m from a pole when a sibling pole on the sibling's route serves it; the mixed-in data itself stays a reject reason. A sibling pole of another funnel standing on this cluster's own cable (within 3 m) now supports the span, route end, bend or branch like an own pole. The cluster's own funnel is the one registered in FINDIM under its ID, even when the spreadsheet holds more homepasses of a neighbour.

## 3.15.14

A cable route that ends within 10 m of the funnel boundary of a neighbouring cluster in the same village (an active funnel) is a hand-over point to that cluster: when that cluster is not part of the run it is a note to confirm the anchor pole in its KMZ, not a reject reason; when it is part of the run, its poles decide as before. New important warning: a street or alley without poles where three or more homepasses get their drop from a pole on another street over more than 30 m (at least two of them over 40 m) is reported with a suggested pole position that makes the longest drop as short as possible. It is not a reject reason (every drop is still within 50 m), but the remarks always mention it, also after the reject reasons of a rejected cluster ('Catatan penting').

## 3.15.13

Funnel boundary: a homepass at most 0.5 m outside the funnel line now counts as on the line (info note, not a reject); both the hand-drawn funnel line and the homepass point carry more uncertainty than that. More than 0.5 m outside is still a reject.

## 3.15.12

One-PIC clusters in different funnels: a homepass more than 50 m from its own cluster's poles but within 50 m of a sibling cluster's pole that this cluster's own cable also passes (a shared pole recorded only once, in the sibling's KMZ) is now a note, not a reject reason; the same applies to the drop path along the street. A sibling pole carrying only the sibling's cable still does not count.

## 3.15.11

A homepass outside the service-area (funnel) boundary is a reject reason at any distance (the 15 m edge tolerance is now 0 m by default). The same applies to a homepass inside another cluster's funnel.

## 3.15.10

New check: a homepass facing a road without cable or pole. When the straight line to the nearest pole crosses other houses, the drop length is measured along the street (OpenStreetMap roads of every class, plus the survey routes as streets); more than 55 m is a reject reason, 50-55 m a note to re-measure. Offline road data: Seranta offers once (and from the menu Vector > Seranta > Offline road data...) to download the OpenStreetMap roads of the whole of Indonesia or one island from download.geofabrik.de in the background; a Geofabrik extract (e.g. indonesia-latest.osm.pbf) in the reference folder or in seranta_cache\pbf is converted once into local packages, so the street and crossing checks work without the OpenStreetMap servers; without any source the report says the check was not done. A survey archive (.zip, .rar, .7z) can be picked directly in the new archive field (or pasted into the folder field); only that archive is extracted. Survey material sent as an archive is extracted automatically before the check: an archive holding whole clusters goes to a folder of the same name next to it, an archive holding only part of the material (KMZ, permit, TSSR) of a cluster folder that already has its homepass spreadsheet goes into that folder without overwriting files. The original archive is left untouched, an archive already extracted is not extracted twice, and an archive that cannot be opened (password, damaged) is reported instead of being skipped silently. The report names the archive the material came from.

## 3.15.9

'NO SPACE' polygons in the boundary folder are treated as empty land, not as an area without a permit: poles and cables through them are allowed, and a homepass inside one is a note to check the polygon; areas named without permit / refused / drop stay a reject reason. Cluster names with a different compass word (Utara, Barat, Timur, Selatan, Tengah) are no longer taken as an already designed twin. The repair steps in the HTML report now follow the same order as the remarks, so the first reject reasons are the same in the HTML, the Word report and the remarks. A homepass drawn twice at the same spot in the survey KMZ is now reported as a duplicate in the KMZ, naming the spreadsheet row of that house; before, the second point was reported as a homepass missing from the spreadsheet.

## 3.15.8

Team obstacle data: put the team file 'Obstacle (Rel KAI, Toll, dll).kmz' in the reference folder and every cable route that crosses an active or inactive railway, a toll road or planned toll road, a protected forest, an industrial or military area, or crosses or runs along a road planned for cable lowering, is a reject reason (the 100 MB file is indexed once, then each cluster reads only its own area in under a second). An inactive railway crossing is now a reject reason. A new pole without a cable route is a reject reason; a pole standing in or recorded by another cluster is only a bill-of-quantities note. Village and district in the homepass spreadsheet and the permit are checked against FINDIM more strictly: a village missing from FINDIM is always a reject reason, the permit checklist gives the FINDIM village and district as the required values, and a permit file name that names another village or district of the same city is flagged. Possible duplicate homepasses with a neighbouring cluster are always listed in the remarks. The same house number in two neighbouring clusters is no longer reported as a duplicate homepass when each house lies in its own cluster boundary and belongs to its own numbering series on that street (house numbers restart per neighbourhood); it is a note to check on imagery. Cross-cluster errors are now charged to the cluster that caused them: when two clusters have different service boundaries, a pole recorded in both KMZ files, a homepass inside the neighbour's boundary and an overlapping boundary are judged by the service boundary they lie in. The cluster whose pole or boundary leaves its own service boundary gets the reject reason; the cluster that is right gets a note naming the neighbour that must fix it (before, both were rejected). A cluster without a community permit (BAKP) is now rejected; before, a missing permit did not appear in the remarks and such a cluster could be approved. A village-level permit kept once in the folder of a neighbouring cluster of the same village (for example 'Bakp Kelurahan Tuutu' for two neighbourhoods) or in the parent folder is used for both, with a note to confirm that it covers this cluster. A scanned permit in a subfolder is recognised from its content, notes made while finding the permit are no longer lost, and a cluster whose ID is found in no file name or content gets a warning (the ID is also read from the document name inside the KMZ). Folders deeper than the Windows path limit are found again. No tolerance on the review limits any more: a homepass more than 50 m from a pole or a span longer than 60 m is a reject reason even when it is less than 1 m over the limit (before, up to 1 m over was only a note to measure again). A new pole inside the toll road reserve (less than 15 m from a toll carriageway) or less than 10 m from an active railway is now a reject reason, like a cable crossing the toll road or railway; a pole near an inactive railway stays a note to check the railway land permit. Every reject reason and the rule it breaks are listed in DASAR_ATURAN.md. Easier HTML report: under the review decision the report now says in plain words what the decision means, lists numbered repair steps (one per finding type, reject reasons first, each with what to do and a link to its standard), and explains the technical terms; the standard cards, F-numbers, map and remarks are unchanged. Survey files are found from their content more often: a scanned permit (BAKP) whose name has neither the word BAKP nor the cluster ID is taken as a permit candidate when it is the only scanned PDF in the cluster folder, permit names such as Berita Acara or Izin Warga are recognised, a TSSR in a subfolder is recognised from its text, the report lists every file that was recognised from its content, and two equally likely permit candidates give a warning. Very large map files of the existing network (hundreds of MB, or thousands of lines without homepasses) are recognised as reference data and are no longer counted as a second cluster map; reading them stops early, which makes such folders several times faster. Folders whose survey files have a path longer than the Windows limit (for example a zip extracted into nested folders) are now read in long-path mode instead of failing with a misleading 'no HPDB' message. When inactive railways cannot be checked (offline or busy servers), standard 10 says so as not checked instead of passing, and a failed download is not retried for 30 minutes, so the check stays fast. Poles in a folder under a parent folder whose name ends in HP are no longer counted as homepasses. Generic business labels such as TOKO KLONTONG are no longer duplicate evidence. Cluster names with different numbers are not taken as a possible duplicate cluster. A shifted area column is reported only when the column pattern shows it. A cluster map without a boundary polygon is now reported; boundary folders with common misspellings (BOUNDRI, BUNDARY, BONDARY) are recognised. In a one-designer network, new poles of two clusters that stand close together on the same road corridor are reported (two rows of new poles where one would do), and a new pole drawn in two clusters within 2 m is reported as the same pole recorded twice. A new pole or cable outside the cluster boundary that lies inside the service boundary of another cluster or village now names that area. Polygons named DROP in the boundary folder are treated as excluded areas instead of part of the cluster. Existing poles recorded in two clusters of one network are a note, no longer a reject reason (new poles recorded twice still are). A pole sheet that lists only the new poles is no longer reported as different from the map. Inactive railway lines are recognised, as a warning to check the railway land permit: because the road data package holds almost none of them, they are now added from a small OpenStreetMap query for inactive railways only (kept 180 days), from lifecycle tags such as disused:railway and razed railways, and from a local file named *REL_NONAKTIF* or *ASET_KAI* (KMZ, KML, GeoPackage, GeoJSON or shapefile) in the reference folder; when none of these can be read the report says inactive railways were not checked. Former sugar-mill lorry tracks are a note naming the mill or plantation as owner, not a railway-asset warning. A cable crossing an inactive railway no longer makes standard 10 fail with an error. The group summary describes non-uniform cluster names correctly. Cluster maps whose cable folder is named LINE, and pole folders named only by height (6M, 7M) are now read; before, such clusters failed or their poles were of unknown type. The same house number on a main road and in an alley of that road (or on another street) is no longer reported as a duplicate homepass. Two cluster names that differ only in their RT/RW/hamlet number are no longer taken as a possible duplicate cluster. Two homepass-spreadsheet checks are more accurate. Area columns that are shifted by one level (district name in the village column, city name in the district column) are recognised from the cluster name, the postal code and the area register, and the report names the correct village, district and city. A spreadsheet row and a map point that do not pair but are each other's nearest within 10 m are reported once as the same house with slightly different coordinates (a warning), and its distance to the pole is also judged with the map point; before, one house gave three findings. Survey QC is fairer when the reference data itself is wrong. An area-register (FINDIM) row whose own columns contradict each other (for example a village listed under one city in the descriptive columns and under another regency in the final columns) is no longer used to reject a cluster: the area check is marked unverified with the reason "inconsistent FINDIM data" and an Approve-with-notes remark. The new cluster route is now compared with the cable routes in Design Lite: when at least half of it runs within 5 m of the cables of a design with the same cluster name under another ID, the cluster is rejected as an area that is already designed (this is found even when Design Lite holds no homepass points for that design); other overlaps are only noted. A new warning flags a possible duplicate cluster or re-survey when a nearby FDT already holds a design whose cluster name is the same or similar under a different cluster ID; the colocation result notes that its homepass total may then count the same houses twice. Standalone scripts now use the QGIS profile cache instead of building a second cache, an unfinished cache folder is cleaned up, and the homepass shapefile is rewritten automatically if any of its files is missing before the import manifest is made. Output shapefiles that are still open in another QGIS window are no longer partly deleted: the run stops with a clear message and nothing is removed (before, the .shx/.prj/.cpg files were lost). Running the tool twice in the same QGIS window now also writes the pole map layer again instead of loading an empty one. One-designer (1 PIC) networks that span clusters with different service boundaries are now judged as one network for cable topology: a cable part that is connected through the neighbouring cluster, or a cable end or branch that sits on a neighbouring cluster pole (within 2 m), is a warning to build both clusters together instead of a disconnected route or an end without a pole. Homepass-to-pole distances and spans still use only the cluster's own poles across service boundaries, as before. When the tool runs on one cluster, the result layers of its neighbouring clusters in the same parent folder are released first so the one-PIC group check can rewrite them.

## 3.15.7

Homepass spreadsheets whose coordinate columns are misspelled (for example HOMEPASS_LONGTITUDE or LATTITUDE) are now read correctly. Before, such a sheet was not recognised, the pole sheet was read as the homepass list instead, and every homepass was reported as missing between the spreadsheet and the KMZ.

## 3.15.6

The HTML summary now lists every finding under its standard (it showed the first 40 per standard), so the HTML alone is complete and identical to the Word report and the QC findings layer.

## 3.15.5

Faster loading of results in QGIS. The satellite base map now asks the imagery server for the native zoom once per area instead of once per loaded layer (a 12-cluster batch could hang for about 10 minutes on a slow network), and each finding layer is inserted directly at its place in the QC FINDINGS group instead of rebuilding the group every time. Findings, remarks and reports are unchanged.

## 3.15.4

Clearer homepass and area-register results. A pair already reported as a duplicate label is no longer listed again as same address. When the area register file is older than 90 days, a cluster ID or a village that is missing from it is reported as a warning to get the latest register instead of an error, in line with the remarks. A spelling suggestion for a village name is shown only when it is in the same subdistrict.

## 3.15.3

The review decision (Reject, Approve with notes or Approve) and the remarks text are now written at the top of the cluster HTML summary and in the Word report, identical to REMARKS.txt, the batch CSV and the combined report. Findings that are reject reasons under the review rules are marked as such in both reports. The one-network group summary is now written even when the cluster folder path is very long. Faster: the cross-cluster boundary comparison, the area-register name lookup, scanned permit pages and finding-layer styles are processed several times quicker, with identical results.

## 3.15.2

Stability and accuracy release. Boundary test now treats an area enclosed twice by a self-overlapping Funnel or BOUNDARY line as inside (it was counted as outside), and the FUNNEL_SEKITAR map layer is drawn with the same rule as the calculation. Road crossings (standard 10) now name the real pole span that crosses, report its estimated mid-span cable height against the road clearance, and no longer miss oblique crossings. A span drawn twice over a pole recorded twice is reported once. In batch runs each finding layer stays in the group of its own cluster. The Word report writes the right unit for every value and lists every finding. A clear warning is shown when survey files exceed the Windows path limit and would be skipped. Faster: scanned permit pages and the combined report are processed several times quicker.

## 3.15.1 – perbaikan pemindaian keamanan (11 November 2026)

- Isi sama dengan 3.15.0. Versi 3.15.0 diblokir pemindaian keamanan plugins.qgis.org (Bandit B110, satu `try/except/pass`
  di `jalan_osm.py` saat membaca berkas keadaan server): pengecualian itu kini dicatat ke log. Nama enum Qt di modul yang
  sama dibuat kompatibel Qt6. CI kini menjalankan Bandit tanpa batas tingkat, sama dengan pemindaian situs.

## 3.15.0 – fokus alat 1, standar 10 persilangan tol/rel/jalan besar (revisi pembuat 10 November 2026)

- **Hanya alat 1**: Seranta kini hanya menampilkan **Survey QC & Design Input** (tanpa nomor). Alat 2-4 tidak ada lagi di
  menu maupun Processing Toolbox; kodenya tetap di paket dan bisa ditampilkan lagi di versi berikutnya
  (`provider.SHOW_TOOLS_2_4`).
- **Standar 10 – persilangan jalan tol / rel / jalan besar** (tambahan Seranta di luar 9 standar Review Strand), dari
  kajian regulasi resmi:
  - `JALUR_MELINTAS_TOL` (**ERROR**, alasan Reject): izin rumija tol dari Dirjen Bina Marga atas rekomendasi teknis BPJT
    & BUJT (PP 23/2024; Permen PU 6/2025; portal Perizinan PU "Crossing Utilitas (Pipa/Kabel)"); kabel udara melintang tol
    praktis tidak disetujui, metode lazim boring/HDD dengan pit di luar rumija tol (>= 30 m, PP 34/2006 Ps. 40).
  - `JALUR_MELINTAS_REL` (**ERROR**): izin Dirjen Perkeretaapian + izin prinsip KAI (PM 36/2011 Ps. 7, 8, 11-12; PP
    56/2009 Ps. 82): >= 6,20 m dari kepala rel & tiang >= 10 m dari as rel terluar, atau >= 150 cm di bawah subgrade.
  - `WARN_JALUR_MELINTAS_JALAN_BESAR`: jalan nasional/arteri (OSM trunk/primary) **atau lebar terbaca >= 4 lajur /
    >= 14 m** (PP 34/2006 Ps. 32: jalan raya minimal 2 lajur per arah @ 3,5 m + median); izin penyelenggara jalan
    (Permen PU 20/PRT/M/2010 Ps. 4, 5, 12: kabel udara >= 5 m, tanah >= 1,5 m, tiang >= 1 m dari tepi bahu/trotoar).
  - `WARN_TIANG_DEKAT_JALAN_TOL` (< 15 m dari jalur tol = di rumija 30 m) dan `WARN_TIANG_DEKAT_REL` (< 10 m dari as rel)
    untuk rute sejajar yang tidak memotong.
  - `INFO_JALUR_MELINTAS_JALAN_SEDANG` (kolektor) dan `INFO_JALUR_MELINTAS_SUNGAI` (Permen PUPR 28/2015 Ps. 22).
  - Lebar jalan (`width`) dan jumlah lajur (`lanes`, `lanes:forward/backward`) dari OSM kini dibaca. Rute yang menyusuri
    jalan (memotong garis as jalan dengan sudut < 25°) tidak lagi dihitung sebagai menyeberang (jalan tol/rel tetap).
- **Unduhan data jalan: andal, cepat, dan sesuai kebijakan OpenStreetMap** (kajian sumber resmi 10 Nov 2026). Di 3.14.1
  cek persilangan selalu "tidak dicek" di banyak jaringan dan tiap server ditunggu sampai 60 detik per cluster. Kini:
  - satu kueri Overpass ringkas (`[bbox]` global, `[timeout:25]`, `[maxsize]`, `out tags geom qt`) ke server publik
    **berurutan** (overpass-api.de, overpass.private.coffee, maps.mail.ru; tidak paralel - wiki Overpass: "No parallel
    running of multiple scripts"), server yang terakhir berhasil didahulukan, batas 20 detik per server dan 35 detik
    untuk seluruh percobaan;
  - pemutus sirkuit: server yang menolak (406/429) diistirahatkan 6 jam, yang sibuk/diam 30 menit, sehingga cluster
    berikutnya langsung melewatinya; kegagalan total diingat 30 menit (juga setelah QGIS dibuka ulang);
  - hasil di memori + cache 30 hari yang dipakai cluster bertetangga; semua server gagal -> cache lama dipakai (diberi
    tanggal); sumber selalu memuat atribusi "(c) OpenStreetMap contributors, ODbL";
  - **paket data jalan Seranta (sumber utama)**: jalan tol, jalan nasional/provinsi/kolektor, rel dan sungai/kanal per
    pulau, dibuat bulanan dari ekstrak Geofabrik oleh alur kerja GitHub `data-jalan` (aset rilis `data-jalan`, ODbL).
    Seranta mengunduhnya sekali per pulau lalu membaca seketika tanpa internet; server Overpass publik hanya cadangan.
    Uji lapangan 10 Nov 2026 (6 cluster): 2 dari 6 "tidak dicek" karena server publik sibuk - dengan paket ini tidak lagi;
  - API penyuntingan api.openstreetmap.org **tidak dipakai** (OSMF API Usage Policy: "not for read-only purposes");
  - **paket data jalan lokal** untuk pemakaian rutin/batch/offline: taruh `*OSM*.gpkg` atau ekstrak Geofabrik
    `*.osm.pbf` (download.geofabrik.de/asia/indonesia.html) di folder data referensi; .pbf diubah sekali menjadi paket
    GeoPackage ringkas di cache, lalu dibaca seketika tanpa internet.
- **Status standar konsisten di semua keluaran** (audit ringkasan teks vs HTML vs Word vs QC_TEMUAN.shp/.kmz vs folder
  QC pada Bitung, Tegal, Pasir Putih): standar yang memuat temuan ERROR/WARNING kini selalu **[CEK]** - sebelumnya
  standar 1, 4, 9 bisa tertulis [OK]/Lolos dan standar 2 "--" padahal ada temuan di dalamnya (mis. HP jauh lewat jalur,
  koordinat HP beda foto, rentang di atas batas regulasi, tiang di luar boundary). Laporan Word kini memuat **semua**
  temuan (dulu catatan "alamat sama" dilewati sehingga jumlahnya bisa beda dari HTML/SHP). Tombol **Unduh laporan
  Word** kini memberi nama berkas ber-kode cluster (dulu selalu `LAPORAN_QC.docx` -> `LAPORAN_QC (5).docx`).
- **RT/RW di nama berkas** (`WARN_NAMA_BERKAS_WILAYAH_BEDA`): mis. folder & HPDB "RT 17" tetapi BAKP bernama "RT_023".
  Temuan RT/RW kini membuat standar 3 **[CEK]** (sebelumnya tetap "--" bila FINDIM tidak ada sehingga kartu HTML tampil
  "belum diverifikasi").
- Uji nyata: Bitung Kakenturan Satu Lingk. 2 & 3 (Jalan Tol Manado-Bitung), Tegal Dukuhwringin RW 03 (Jalur KA
  Tegal-Prupuk), Pasir Putih RT 17 (CLUSTER_NAME "RT 23", BAKP "RT_023").

## 3.14.1 – ringkasan standar lebih jelas, cek RT/RW HPDB, persilangan jalan tol/rel (revisi pembuat 9 November 2026)

- **Ringkasan 9 standar ditulis per bagian**, tiap bagian punya status sendiri, sehingga terlihat bagian mana yang membuat
  standar [CEK]. Standar 4: "HP duplikat" (koordinat/label/ID sama, juga lintas cluster) dipisah dari "Kecocokan HPDB-KMZ".
  Standar 2: Funnel/RFS, HP masuk BOUNDARY cluster lain, BOUNDARY tumpang tindih, tiang ganda (jumlah tiang kini sama dengan
  remarks). Standar 5: HP di luar Funnel dipisah dari HP di luar BOUNDARY KMZ. Standar 9: rentang > 60 m dipisah dari
  rentang 50-60 m. Alasan "tidak dicek" selalu ditulis; ada baris arti status. Status standar dan keputusan review tidak
  berubah (uji 13 cluster nyata: Kediri, Minahasa, Pasir Putih).
- **RT/RW-lingkungan HPDB** (WARN_HPDB_RT_RW_TIDAK_SESUAI): kolom RT, RW/lingkungan dan CLUSTER_NAME dibandingkan dengan
  nomor wilayah di nama Funnel/folder cluster dan dengan tetangga terdekat (rumah RT 24 di tengah rumah RT 17, radius 60 m).
- **Persilangan jalan tol / rel / jalan arteri** (WARN_JALUR_MELINTAS_TOL, WARN_JALUR_MELINTAS_REL,
  INFO_JALUR_MELINTAS_JALAN_BESAR) dari data jalan OpenStreetMap: file *OSM* di folder referensi atau unduhan Overpass
  (cache 30 hari; offline = tidak dicek). Dasar resmi: PP 23/2024 Pasal 71 & 75 dan SE Dirjen Bina Marga 11/SE/Db/2017
  (tol; angka 5 m Permen PU 20/2010 tidak dipakai karena Pasal 3 mengecualikan jalan tol), PM Perhubungan 36/2011
  Pasal 7, 8, 11 (rel: >= 6,20 m dari kepala rel, tiang >= 10 m dari as rel, >= 150 cm di bawah subgrade), Permen PU
  20/PRT/M/2010 Pasal 12 ayat (6) (jalan non-tol, tetap berlaku menurut Permen PU 6/2025).
- **Perbaikan**: garis temuan CLUSTER_LAIN_DIGABUNG dulu menyambung semua HP urut baris HPDB (garis silang-menyilang di
  peta), kini garis tepi sebaran HP; labelnya jumlah HP, bukan meter. Bentangan jalur di luar BOUNDARY tidak lagi
  digabung lintas garis jalur yang tidak bersambung.

## 3.14.0 – berkas dikenali dari isi, remarks sederhana, jenis data otomatis (revisi pembuat 8 November 2026)

- **Remarks sederhana (bawaan)**: kalimat pendek tanpa nomor baris/angka, mis. "Reject: Ada tiang duplikat dengan cluster
  X, dan ada garis jalur yang digambar dobel. Mohon dicek kembali keseluruhannya." Status & urutan sama dengan remarks
  rinci; rincian tetap di REMARKS.txt dan kolom `remarks_rinci` REMARKS_BATCH.csv. Gaya lama: Advanced > Detailed.
- **Jenis data otomatis**: tiap cluster dinyatakan "1 PIC / berdampingan dengan ..." atau "cluster mandiri".
- **Berkas dikenali dari isinya**: HPDB dari kolom LATITUDE/LONGITUDE walau nama tanpa HPDB/salah ketik (HPBD, HDPB,
  HOMEPAS); salinan cadangan dilewati; KMZ cluster lain yang tersalin tidak terpilih; Design Lite/Funnel/attributes,
  TSSR dan BAKP yang namanya diubah/salah ketik dikenali dari isi.
- **Satu folder berisi banyak cluster** (banyak KMZ, atau banyak HPDB+KMZ+dokumen) dipecah otomatis ke `_PER_BERKAS/`
  dan diperiksa per cluster. Uji folder '1 pic design' (13 KMZ Suka Karya + KMZ 1 PIC Tomohon): dulu berhenti, kini 20
  cluster diperiksa di QGIS pengguna dengan data funnel asli.
- Diuji dan ditolak: nama wilayah induk sebagai bukti satu funnel (Tomohon: tiap lingkungan funnel sendiri).
- Istilah perusahaan dihapus dari teks pengguna. Data Suka Karya ber-HPDB: temuan identik 3.13.0.

## 3.13.0 – integritas jalur: satu jaringan kabel utuh yang ditumpu tiang (revisi pembuat 6 November 2026)

- **Jalur tanpa tiang** (JALUR_TANPA_TIANG, reject): bagian jalur tanpa tiang diukur SEPANJANG JALUR sampai tiang terdekat
  dan dinilai dengan batas bentang yang sama (USDA RUS 1751F-630): jalur tanpa satu pun tiang, ujung jalur > 60 m dari tiang
  terakhir, dua tiang lewat percabangan tanpa tiang. Lingkar jalur tanpa titik tiang kini ditelusuri.
- **Jalur terputus** (JALUR_TERPUTUS, reject): bagian jalur bertiang yang tidak tersambung ke jaringan cluster (ITU-T G.984.1).
- **Percabangan tanpa simpul/tiang**: ujung atau titik sudut garis yang menempel di garis lain tanpa disambung; percabangan
  dan ujung jalur tanpa tiang kini masuk remarks sebagai alasan reject (FOA Aerial Workmanship; RUS 1751F-650).
- Catatan baru: garis bersilang tanpa simpul, garis bertumpuk/bolak-balik (BOQ kabel ganda), tiang NP & jalur di luar
  BOUNDARY (di boundary cluster saudara 1 PIC = catatan), HP di bagian jalur yang tidak tersambung ke titik masuk colo FDT.
- KMZ tanpa tiang/tanpa jalur kini mendapat remarks Reject di rekap batch. Rentang yang dihitung ulang dengan tiang saudara
  menyebut semua bagian > 60 m.
- Saklar profil `route_integrity`; false = identik 3.12.0 (Suka Karya 458 temuan; remarks identik pada 5.200 kombinasi).

## 3.12.0 – jalur ditumpu tiang cluster saudara 1 PIC, setiap aturan bersumber (kajian REVIEW STRAND Suka Karya, November 2026)

- **Rentang lewat tiang saudara**: bentang = jarak titik tumpu berurutan (USDA RUS Bulletin 1751F-630 "Span Length";
  Corning AEN 14). Tiang cluster saudara 1 PIC/satu funnel yang dilewati jalurnya (<= 5 m) dan <= 3 m dari garis rentang
  (aturan tiang sendiri) memecah rentang; rentang terpanjang dinilai ulang. Suka Karya: KOTA RT 04 240 m -> 53 m; RT 10
  547 m -> 154 m.
- **Belokan/ujung/percabangan di tiang saudara** (<= snap_m) -> INFO_TITIK_JALUR_DI_TIANG_SAUDARA + pengingat treklam/tambat
  (USDA RUS 1751F-650). Suka Karya: 23 titik.
- Tiang saudara dihitung bila <= 5 m dari jalurnya (GPS.gov 4,9 m; data: 98 % tiang <= 5 m, 68 % <= 2 m). HP > 50 m:
  39 HP tercover (3.11: 27 dengan syarat 2 m yang terlalu ketat).
- Pengaman: bila bagian 1 PIC gagal, temuan dikembalikan dan cek inti tetap utuh (bug akar negatif ditemukan di RT 03).
- Saklar profil baru `cross_1pic_route_support`; semua saklar 1 PIC false = identik 3.10.0.
- Sumber setiap aturan 1 PIC dicantumkan di DASAR_ATURAN.md dan profil (kebijakan internal ditandai INTERNAL).

## 3.11.0 – 1 PIC / berdampingan dinilai sebagai satu wilayah (revisi pembuat, 5 November 2026)

- **Boundary bertumpuk diterima**: irisan BOUNDARY dan HP di BOUNDARY cluster saudara dalam 1 PIC / berdampingan yang satu
  funnel (atau, tanpa data referensi, satu wilayah induk: BAKP/TSSR identik, BOUNDARY induk sama) menjadi catatan
  (INFO_BOUNDARY_BERIRISAN_1PIC, INFO_HP_DI_BOUNDARY_SAUDARA_1PIC), bukan alasan reject.
- **Lintas funnel tetap ERROR**: boundary/HP yang masuk funnel lain tetap penghalang, ditandai "LINTAS FUNNEL".
- **HP > 50 m tercover tiang saudara** (INFO_HP_TERCOVER_TIANG_SAUDARA): HP > batas ke tiang sendiri tetapi <= batas ke
  tiang cluster saudara yang dilewati jalur kabel -> catatan + saran desain; standar 1 dihitung ulang. Suka Karya: 39 HP
  > 50 m, 27 tercover, 12 tetap reject. Peringatan akses lewat jalur tetap, dengan tiang saudara sebagai alternatif.
- Rekap grup/strand memisahkan irisan diterima vs perlu diperbaiki, dan menghitung HP tercover tiang saudara.
- Saklar profil `cross_1pic_overlap_ok`, `cross_1pic_pole_cover` (bawaan true); false = hasil identik 3.10.0.
- Uji `tests/test_v311.py` (sama funnel, lintas funnel, tanpa data funnel, saklar mati, remarks, rekap grup).

## 3.10.0 – analisis 1 PIC / cluster berdampingan lebih cerdas (review strand Jambi Suka Karya, 13 cluster RT, November 2026)

Status review tidak bergeser: batch Suka Karya 3.9.5 vs 3.10.0 hanya berubah pada temuan yang dimaksud; 5.200 kombinasi
temuan nyata memberi status yang sama, dan teks remarks identik untuk jenis temuan yang tidak diubah.

- **Strand / wilayah induk** (`grup.strands`, `REKAP_STRAND_*.txt/.csv`): cluster dengan funnel sama, BAKP identik atau
  TSSR identik disatukan di atas grup 1 PIC (Suka Karya: 13 cluster, 2 sub-jaringan). Isinya sub-jaringan, rekonsiliasi
  HP TSSR/BAKP/HPDB (TSSR 1.242 HP vs HPDB 1.029 HP) dan remarks strand <= 255 karakter.
- **TSSR strand**: TSSR identik di beberapa cluster -> WARN_TSSR_DIPAKAI_BERSAMA, menggantikan "TSSR 1242 HP vs HPDB n HP".
- **Rekap grup**: irisan BOUNDARY per pasangan dengan baris HP di irisan; irisan < 100 m2 tanpa HP = bersinggungan;
  tiang bersama baru (BOQ ganda) vs eksisting (dicatat dua kali); rencana FDT grup terpadu/tidak terpadu + kapasitas colo
  bersama + sisa kapasitas; remarks grup <= 255 karakter; "file BAKP identik" per pasangan diringkas sekali.
- **Remarks**: HP di boundary tetangga yang seluruhnya di irisan digabung ke frasa tumpang tindih (kedua cluster menyebut
  baris yang sama); irisan urut luas terbesar dengan tiga tingkat; versi rinci tidak menggeser alasan reject berikutnya;
  nama cluster seragam (bug "dgn cluster X" / "dgn X").
- **Jalur berimpit simetris** (A->B = B->A).
- **Cek baru**: WARN_HPDB_CLUSTER_NAME_CAMPUR (label cluster campur, HP pindahan), WARN_BOUNDARY_TIDAK_VALID (poligon
  memotong diri), INFO_NAMA_FILE_HP_BEDA (jumlah HP di nama berkas), kolom wilayah sheet lain yang tertukar (tidak lagi
  dicocokkan ke FINDIM wilayah jauh).
- Modul baru `konsistensi.py` (murni Python); uji `tests/test_v310.py` (29 pemeriksaan).

## 3.9.5 – cek tambahan dari review Jambi, Tegal, Minahasa dan Cianjur (November 2026)

Semua cek lama tetap sama (diuji ulang pada 7 set data: hasil 3.9.4 vs 3.9.5 hanya bertambah temuan baru).

- **TSSR vs HPDB** (baru, `tssr.py`): ID cluster di nama file TSSR, jumlah homepass ("Home Pass and Occupation", juga
  format ribuan `1,242 HP`), dan kelurahan di alamat dibandingkan dengan HPDB. Contoh: TSSR Argenta 6 ber-ID 21100218859
  (HPDB 21100232646); TSSR Nyalindung 177 HP (HPDB 169); TSSR Suka Karya 1.242 HP (TSSR induk RT 014).
- **Area tanpa izin di folder BOUNDARY**: poligon bernama/ber-subfolder `TIDAK DAPAT IZIN`, `NO SPACE`, `tanpa izin`,
  `dilarang`, dsb. tidak lagi dihitung sebagai cakupan cluster. HP di dalamnya = ERROR (standar 5), tiang di dalamnya =
  ERROR, jalur kabel >= 5 m melintasinya = WARNING.
- **Foto evidence**: HP tanpa foto di dekatnya tetapi ada foto berlabel SAMA berjarak > 30 m = WARNING "koordinat HP
  kemungkinan salah" (Minahasa: '?-28' 150 m, '?-29' 202 m). Foto rumah tanpa pasangan HP di HPDB = INFO (Minahasa: 7
  foto). Label dibandingkan ketat ('?-1' bukan '1').
- **Karakter tak terlihat di HPDB** (zero-width space, U+FFFD, kontrol) = WARNING (Tegal: 5 baris).
- **BAKP hasil scan**: INFO + catatan REMARKS bahwa tulisan tangan (Cluster ID/HP, RT/RW, kompensasi, centang verifikasi,
  tanda tangan) wajib dibaca manual. Status remarks tidak berubah karena catatan ini.
- **NP bisa dihapus**: bila dua NP calon hapus bersebelahan dan rentang gabungannya > 60 m, keterangannya diberi
  "jangan dihapus bersamaan dengan ...". Jumlah temuan tetap.
- Daftar periksa BAKP: nama vendor juga diambil dari nama folder cluster (`..._50HP_EKSPANINDO IOH PULSAR`).
- Versi aturan 2026.11-r13.

## 3.9.4 – peta dasar satelit tanpa tulisan "Map data not yet available"
- Penyebab: Esri World Imagery tidak punya citra di semua zoom (Tomohon: ada s.d. zoom 18). Untuk ubin yang tidak ada,
  server mengirim gambar pengganti bertulisan "Map data not yet available"; layer 3.9.2–3.9.3 (zmax 19) menampilkannya.
- Perbaikan: layer dipasang dengan zoom aman 17, lalu Seranta menanyakan zoom asli tertinggi di wilayah QC ke layanan
  `tilemap` Esri (JSON kecil, di latar belakang, QGIS tidak menunggu) dan menaikkan zmax ke 18/19 bila memang ada. Di atas
  zoom asli, ubin diperbesar dengan interpolasi bilinear (halus). Hasil disimpan per wilayah (~150 km).
- Lebih cepat: cache jaringan QGIS minimal 1 GB (bawaan 256 MB), sehingga ubin yang pernah dilihat tampil seketika.
  Layer peta dasar dari versi sebelumnya otomatis diperbaiki.
- Peta laporan HTML: perbaikan yang sama (maxNativeZoom dari tilemap Esri, keepBuffer, tanpa unduh ulang saat zoom).
- Tidak ada perubahan analisis.

## 3.9.3 – pengamanan rilis berlapis
- Uji serangan pada 3.9.2: orang yang membuat kunci sendiri, lalu mengganti kunci dan nama pembuat di `keaslian.py`,
  bisa membuat salinan tampil "ASLI ... ditandatangani <nama lain>". Celah ini ditutup:
  - setiap status keaslian menyebut **sidik kunci** rilis; sidik resmi `92C4-D078-D1FC-1C5B` juga diterbitkan di
    metadata (halaman plugins.qgis.org), NOTICE.md, README.md dan GitHub;
  - cek silang: kunci di `keaslian.py` harus cocok dengan `SIDIK_RESMI` dan dengan sidik di metadata.txt, NOTICE.md dan
    README.md, kalau tidak → TIDAK RESMI (kunci diganti);
  - verifikasi online di dialog About: isi salinan dicocokkan dengan `RILIS_RESMI.json` di GitHub pembuat;
  - pemeriksa independen `scripts/rilis_resmi.py` (pengganti `seranta_rilis.py`) membawa kunci resmi sendiri, tidak
    menjalankan kode paket yang diperiksa, dan menyatakan salinan berkunci lain sebagai PALSU. Juga dipakai untuk Seuntai.
- Tidak ada perubahan analisis.

## 3.9.2 – label umum (RUKO-1) & peta dasar satelit
- Label umum = kata generik + nomor unit (RUKO-1, Toko 2, KIOS A3, Kos No 12) diperlakukan sebagai pengenal lemah, karena
  penomoran seperti ini diulang di setiap deret/lingkungan. Label sama di dua cluster: ERROR hanya bila <= 5 m
  (`generic_label_match_m`); 5–25 m menjadi WARNING "cek citra"; > 25 m tidak dilaporkan. Keterangan menyebut apakah deret
  kedua cluster saling tumpang (kemungkinan disurvei dua kali) atau bersambung (kemungkinan unit berbeda). Berlaku juga di
  dalam satu cluster. Kasus nyata: Tomohon "RUKO-1" L3 vs "Ruko-1" L7, 17 m, deret bersambung → WARNING (sebelumnya ERROR).
- Nama usaha khas, nomor urut survei (?327, ? -37) dan nomor rumah biasa tidak berubah. Uji regresi 3.9.1 vs 3.9.2 pada
  TOMOHON (KMZ saja), JAMBI dan TOMOHON mode HPDB: hanya temuan RUKO di atas yang berubah.
- Peta dasar pembuktian di QGIS: satu layer XYZ Esri World Imagery di dasar daftar layer saat hasil QC dimuat, dipakai ulang
  untuk semua cluster; pilihan Satelit / Peta jalan (OSM) / Tanpa di panel QC Navigator (tersimpan). Ikut di "Copy picture"
  dan laporan Word Navigator. Peta HTML langsung membuka citra satelit bila online.
- Keterangan temuan panjang di shapefile QC dipotong rapi (batas 254 byte), tanpa karakter rusak.

## 3.9.1 – perbaikan paket rilis
- Berkas di dalam zip tidak lagi membawa izin eksekusi (rw-r--r--), sehingga pemeriksaan *File Permissions*
  plugins.qgis.org lolos (skor pindai 100%). Tidak ada perubahan analisis; hasil QC sama dengan 3.9.0.

## 3.9.0 – wilayah induk / paket 1 PIC, lisensi GPL v3 + pasal 7, rilis bertanda tangan
- BOUNDARY yang identik (poligon yang sama disalin ke KMZ beberapa cluster) dilaporkan sekali sebagai boundary induk:
  "boundary KMZ = boundary induk '<nama>' (sama di N cluster lain)". Remarks tidak lagi habis untuk mendaftar cluster
  satu per satu, dan ratusan catatan "HP di tepi BOUNDARY cluster saudara" tidak muncul lagi.
- Ringkasan grup menyebut wilayah induk dan jenis grup: satu jaringan (1 PIC desain), paket survei 1 PIC
  (dokumen/boundary sama, jaringan terpisah), atau berdampingan. Dokumen bersama (BOUNDARY/BAKP identik) disebut dengan
  jumlah clusternya.
- Nama pendek cluster tanpa ID mempertahankan bagian pembeda (RT/RW/lingkungan); frasa tiang ganda punya versi pendek
  agar tetap masuk 255 karakter.
- Lisensi GPL-3.0-or-later dengan syarat tambahan pasal 7: nama pembuat dipertahankan, versi modifikasi berganti nama &
  ditandai, tidak boleh mengaku sebagai pembuat; merek Seranta tidak dilisensikan. Versi s.d. 3.8.2: GPL-2.0-or-later.
- Rilis resmi ditandatangani digital (Ed25519, `RILIS.json`); kepala laporan dan dialog About menampilkan ASLI /
  DIMODIFIKASI / TIDAK RESMI. Kunci, sidik dan tanda tangan disimpan sebagai bilangan (lolos pemindai rahasia
  plugins.qgis.org). Alat rilis: `scripts/seranta_rilis.py`.

## 3.8.2 – lintas cluster mode KMZ saja / KMZ 1 PIC, laporan gabungan
- Cek lintas cluster berjalan pada mode tanpa HPDB dan KMZ 1 PIC yang dipecah per area (tiang ganda, HP di BOUNDARY
  cluster lain, BOUNDARY tumpang tindih, grup 1 PIC); BOUNDARY di akar folder area terbaca; label survei '? -37'
  dicek; penomoran label yang diulang per area tidak dianggap duplikat lintas cluster; jalur berimpit dicatat sebagai info.
- Laporan HTML gabungan REKAP_GRUP_1PIC_*.html / REKAP_BATCH_*.html: tab laporan lengkap tiap cluster, remarks tambahan
  + status per cluster, catatan grup, unduh Word semua cluster + CSV remarks.
- BAKP PDF dengan object stream (CamScanner) terbaca per halaman; ID cluster lain di judul PDF BAKP ditandai; vendor
  tanpa ekstensi file; ID cluster yang belum ada di FINDIM lama (> 90 hari) menjadi catatan; folder EVIDEN dikenali;
  REKAP batch memisahkan kolom Proses dan Remarks; HP yang sudah disebut "> 50 m" tidak diulang sebagai akses.

## 3.8.1 – QC survei tetap jalan tanpa HPDB (QC KMZ saja)
- Alat 1: folder cluster tanpa HPDB (mis. hanya `1 PIC TOMOHON.kmz`) tidak lagi gagal "No homepass spreadsheet". Titik HP
  diambil dari folder HP di KMZ dan hanya cek berbasis KMZ yang dijalankan: tiang, jalur, rentang, jarak dan akses rumah ke
  tiang, HP duplikat koordinat, boundary/Funnel, Design Lite dan lintas cluster.
- Satu KMZ berisi beberapa area (mis. KMZ "1 PIC" dengan beberapa lingkungan, masing-masing punya folder HP, tiang,
  jalur dan BOUNDARY) dipecah otomatis ke `_KMZ_PER_AREA\<area>` dan diperiksa per area, lalu direkap di REKAP_BATCH.
- Cek yang memakai HPDB dilewati: HPDB vs KMZ, ID/alamat, administrasi FINDIM, BAKP otomatis. `HP.csv` dan
  `manifest_input.json` tidak dibuat; titik HP disimpan sebagai `HP_KMZ.shp` (hanya peta/QC, bukan input desain).
- Peringatan jelas di log QGIS, laporan, ringkasan standar dan REMARKS ("TANPA HPDB – bukan review lengkap"); nomor temuan
  memakai urutan titik KMZ (`titik KMZ n`), bukan baris HPDB.
- Mode ini hanya aktif bila tidak ada satu pun HPDB; run dengan HPDB tidak berubah (temuan identik dengan 3.8.0).

## 3.8.0 – anggota FAT dari FAT Coverage, jarak sepanjang jalur, tiang seberang jalan, akses rumah
- QC APD (alat 4) *Rumah terlalu jauh dari FAT*: anggota FAT = HP (endpoint keluaran desain) di dalam poligon FAT Coverage
  milik FAT; jarak diukur sepanjang jalur kabel (graf kabel + drop dari tiang/garis drop), garis temuan mengikuti jalur.
  HP ber-SUPID salah tidak lagi membuat FAT lain "terlalu jauh" (tetap dilaporkan HP_WRONG_FAT_AREA).
- *Rentang tiang ke tiang*: tiang sampai 7 m dari garis kabel (tiang di seberang jalan; lebar jalur jalan sedang 2 × 3,5 m)
  dihitung tiang penopang, sehingga kabel yang menyeberang kiri-kanan jalan tidak menjadi bentang palsu.
- *Tiang nganggur*: NP tidak dilewati kabel = ERROR dengan tikor (lintang, bujur); EP dan tiang yang dilewati kabel feeder
  boleh. Alat 1: NP = WARNING dengan tikor, EP = INFO; tikor juga di remarks.
- Alat 1 – akses rumah (`akses.py`): WARN_HP_JAUH_LEWAT_JALUR (tiang → jalur → rumah > 55 m walau garis lurus ≤ 50 m) dan
  WARN_HP_AKSES_DALAM (rumah > 40 m dari jalur survei: rumah di belakang rumah lain, akses masuk perlu dicek). HP jauh dari
  tiang kini juga mencantumkan tikor.
- Lebih cepat: indeks poligon, ruas kabel dan FAT (6.000 HP / 300 FAT: aturan inti 10,2 s → 1,4 s; FAT_COVERAGE 10 s → 0,1 s).
- Profil: parameter baru `span_side_tol_m` (7 m) dan `hp_access_max_m` (40 m). Versi aturan 2026.11-r10.

## 3.7.0 – menu berbahasa Inggris, satu isian per alat
- Menu, form, opsi, pesan proses dan panel Navigator QC berbahasa Inggris; laporan dan remarks tetap berbahasa Indonesia.
- Setiap alat cukup satu isian (folder); pengaturan lain dipindah ke Advanced dengan nilai bawaan yang sama.
- Handbook bawaan dihapus; deskripsi plugin dipersingkat; changelog di metadata hanya versi terbaru.

## 3.6.2 – siap Qt6 / QGIS 4
- Modul gambar peta (`snapshot.py`) mengimpor Qt hanya lewat `qgis.PyQt`; impor cadangan PyQt5 langsung dihapus sehingga cek Qt6 plugins.qgis.org lulus.
- Tidak ada perubahan aturan atau hasil QC (versi aturan tetap 2026.10-r9).

## 3.6.1 – stabil dan sama hasilnya di semua wilayah
- Jarak pendek di modul murni Python memakai jari-jari ellipsoid WGS84 di lintang setempat (`geodesi.py`), selaras pengukuran ellipsoid QGIS (galat 1,3e-8 terhadap Vincenty, 11 LS – 60 LU).
- Grid pencarian tetangga berukuran meter (sel bujur diperlebar 1/cos lintang, indeks floor): pasangan di tepi radius tidak terlewat; toleransi snap jalur ke tiang dihitung di lintang cluster.
- Urutan tetap: cluster saudara dibandingkan menurut kode/nama/folder, kecocokan setara dipilih menurut urutan baris, penelusuran folder diurutkan; temuan dan remarks tidak bergantung urutan folder, ZIP, atau hash seed Python.
- Luas irisan BOUNDARY dibulatkan sesuai resolusi sampel; shapefile hasil yang tidak lengkap (file lama terkunci di Windows) dilaporkan sebagai gagal tulis.
- Diuji: grup Minahasa dan Jambi dipindah ke 5 wilayah + urutan acak + ulang (0 beda); di QGIS 3.40.14 cluster 209/210/213 dijalankan dua kali dengan urutan terbalik, semua hasil identik. Versi aturan 2026.10-r9.

## 3.6.0 – 1 PIC desain, cluster digabung, remarks otomatis
- Deteksi cluster satu jaringan / satu PIC (tiang bersama, kabel tersambung, sub-folder KMZ cluster lain, BAKP identik, BOUNDARY berdampingan) dan cek grup sekaligus (REKAP_GRUP_1PIC_<ID>.txt/.csv).
- BOUNDARY induk yang memuat cluster saudara (BOUNDARY_MEMUAT_CLUSTER_LAIN), cluster lain yang digabung ke satu HPDB/KMZ (CLUSTER_LAIN_DIGABUNG), folder cluster bertingkat, perbaikan cache batch.
- Cek baru: tiang ganda di KMZ, sheet Pole HPDB vs KMZ, HP tanpa foto evidence, CLUSTER_NAME kosong, nomor rumah beda blok; BAKP dibaca semua halaman.
- Remarks review otomatis (maks 255 karakter, Reject / Approve dgn catatan / Approve, nomor baris HPDB asli). Versi aturan 2026.10-r8.

## 3.5.9 – deteksi duplikat berdasarkan label survei
- Pencocokan bertingkat berdasarkan koordinat, label survei, nama usaha, nomor rumah dan jalan, kemiripan nama, serta jarak antartitik.
- Label survei yang sama diperiksa juga dalam satu cluster (HP_DUPLIKAT_LABEL); parameter toleransi tersedia di profil.
- Versi aturan 2026.10-r7; kategori dasar INTERNAL+RISET dikenali oleh inti QC.

## 3.5.8 – QC lintas cluster
- Pemeriksaan duplikat homepass, homepass di boundary cluster saudara, boundary bertumpuk, dan kode cluster berulang.
- Boundary dan homepass pembanding ditampilkan pada gambar temuan dan peta interaktif.

## 3.5.7 – bukti temuan langsung di laporan
- Panel bukti bertab di setiap temuan HTML: Gambar (statis; salin/unduh PNG) · Aturan vs nilai (syarat, nilai, selisih, %) ·
  Data sumber (kutipan baris HPDB / atribut tiang, FAT/FDT, HP, kabel; kolom penentu disorot; nama berkas) · Jejak (audit).
- Peta interaktif: tombol Salin gambar / Unduh gambar tampilan saat ini (judul, koordinat pusat, skala, utara).
- HP duplikat: baris ganda yang tidak punya titik KMZ tidak lagi dilaporkan terpisah (satu akar masalah, satu temuan).
- Token desain diselaraskan dengan pola sistem desain telco besar (netral merek): aksen petrol-teal, warna status
  fungsional, ikon tingkat berbentuk berbeda (aman buta warna), IBM Plex Mono (OFL) untuk kutipan data.
- 62 uji otomatis.

## 3.5.6 – peta temuan interaktif di setiap laporan
- Laporan HTML alat 1 dan alat 4 kini memuat peta temuan (Leaflet 1.9.4, BSD-2, disematkan; jalan tanpa internet).
- Klik temuan: isi, tindakan, nilai vs batas, panjang garis, gambar, centang review (sinkron), koordinat desimal & DMS,
  objek di sekitar (≤ 25 m), temuan lain di sekitar (≤ 30 m), tautan citra satelit / Earth 3D / Street View.
- Klik objek: atribut lengkap (HP dari HPDB, tinggi tiang, premises & splitter FAT, core kabel, folder KMZ) dan temuan
  yang melekat.
- Peta dasar citra satelit / jalan opsional saat online (atribusi tampil); saring tingkat, lapisan, cari, ukur jarak,
  layar penuh, navigasi keyboard; tombol "Tampilkan di peta" di setiap temuan.
- Tampilan laporan diperbarui: kepala navy–teal, Poppins + Inter tertanam, ubin KPI membulat, mode gelap.

## 3.5.5 – nomor menu sesuai urutan kerja
- Menu: 1 Siapkan Input + QC Survei → 2 Alokasi FDT & FAT (sebelum desain) → (desain otomatis) → 3 Pasca-Desain → 4 QC APD.
- ID algoritma Processing tidak berubah (skrip/model lama tetap jalan); teks bantuan, handbook dan README disesuaikan.

- Handbook interaktif: peta perjalanan Alat 1 → 2 → desain otomatis → 3 → 4 yang bisa diklik (daftar periksa tersimpan),
  pemandu langkah, kamus temuan (125 kode, bisa dicari), uji pemahaman, pencarian, tema terang/gelap, cetak PDF.
## 3.5.4 – koreksi hasil tinjauan ulang data nyata
- BAKP: lencana aplikasi pemindai ("Dipindai dengan CamScanner") yang tertanam kecil di setiap halaman tidak lagi dilaporkan
  sebagai stempel/tanda tangan ditempel digital (sebelumnya positif palsu ERROR pada BAKP Minahasa Roong).
- Alat 1: rentang tiang yang muncul dua kali karena dua garis jalur bertumpuk dinilai sekali (temuan bentang 50–60 m dan
  kabel rendah tidak lagi ganda); jumlah rentang ganda dicatat di laporan.
- 60 uji otomatis.

## 3.5.3 – hasil QC lebih tepat dan jelas
- Alat 1 standar 4: rumah yang sama (no. rumah HPDB = nama titik KMZ) dengan koordinat bergeser 5–30 m dilaporkan sekali
  sebagai `HP_BERGESER` (perlu ditinjau), bukan dua temuan "tidak ada" (galat GPS ponsel 7–13 m di permukiman).
- Titik di folder DUPLIKAT/ERROR KMZ hanya dihitung sebagai duplikat, tidak lagi sebagai "KMZ tidak ada di HPDB".
- Catatan cakupan bila KMZ ≥ 1,5× HPDB dan bila CLUSTER_NAME HPDB bercampur.
- Alat 4: garis folder "Keterangan Infra" adalah penanda, bukan kabel (slack, BOM, rasio pancingan tidak lagi terpengaruh).
- Pancingan tidak ditandai "tanpa status COLO/NEW INFRA".
- QC-06: bila sebagian perangkat belum bisa dicek, status "Belum bisa dicek" (bukan "Lolos").
- Aturan lolos yang punya keterbatasan cakupan ditulis "Lolos dengan catatan" di HTML dan Word.
- Versi aturan di laporan = versi logika kode (2026.10-r5), bukan angka lama di file profil.
- 59 uji otomatis (uji baru `tests/test_v353.py`).

## 3.5.2 – laporan interaktif, gambar temuan dan laporan Word
- Setiap temuan punya ID tetap (F-0001 di alat 1, ID temuan di alat 4) yang sama di HTML, Word, layer temuan dan Navigator QC.
- Gambar peta per temuan (sorotan geometri, label tiang/perangkat, skala, arah utara; tanpa peta dasar/internet) di
  folder `QC_GAMBAR`, tertanam di HTML dan Word.
- Laporan Word (`<KODE>_LAPORAN_QC.docx`, `QC_APD_LAPORAN.docx`): ringkasan per aturan/standar, lalu satu bagian per temuan
  (arti, tindakan, nilai vs batas, lokasi, dasar aturan, kolom catatan reviewer, gambar peta).
- Laporan HTML bergaya sistem desain perusahaan (netral merek, huruf Inter, warna kontras WCAG AA, mode gelap): ubin KPI,
  tautan langsung `#F-0001`, pintasan keyboard (j/k/x/g/o/?), status "sudah dicek" per temuan + rekap review CSV, gambar
  bisa diperbesar, tombol unduh Word.
- Navigator QC: tombol "Salin gambar" (tempel langsung di Word) dan "Laporan Word" untuk temuan yang tampil (gambar dari
  peta QGIS saat itu).
- Tinggi kabel tengah bentang: tanam tiang 1/6 panjang (standar konstruksi jaringan distribusi nasional), lendutan desain
  1,5 %, pita tinjau 4,7–5 m (NESC 232-1) hanya diringkas, catatan per rentang hanya bila < 4,7 m.
- Label bentang dan tinggi kabel tidak lagi menyatu (bentang di atas garis, tinggi kabel di bawah garis putus-putus).
- Alat 1 yang dijalankan dua kali dalam satu sesi QGIS tidak lagi gagal menulis ulang QC_TEMUAN (status review lama
  dibaca langsung dari .dbf, tanpa mengunci file).
- Standar 7 (colo FDT) yang tidak terpenuhi kini "perlu ditinjau" (keputusan perencanaan), bukan "wajib diperbaiki".
- 55 uji otomatis.

## 3.5.1 – toleransi berbasis acuan (lolos / tinjau / gagal)
- Alat 1: HP yang hanya beberapa meter di luar garis BOUNDARY KMZ dicatat INFO "di tepi BOUNDARY" (toleransi GPS ponsel,
  bawaan 10 m; GPS.gov 4,9 m langit terbuka, Merry & Bettinger PLOS ONE 2019 7–13 m urban). Lebih jauh dari itu tetap
  "wajib diperbaiki". Jarak dan batas kini tercatat di setiap temuan BOUNDARY, Funnel dan jarak HP ke tiang.
- Alat 1: double tagging Design Lite punya pita tinjau (HP 2–5 m, tiang baru 1,5–10 m); tiang survei yang tidak dilewati
  jalur menjadi WARNING (tinjau), bukan wajib diperbaiki.
- Alat 3: vonis link budget memakai nilai redaman desain (1:4 7,25 dB, 1:8 10,38 dB, konektor 0,25 dB) + margin 3 dB;
  nilai maksimum komponen (worst-case) dilaporkan sebagai "budget tipis" agar cadangan tidak dihitung dua kali.
- Alat 4: jarak slack hanya dinilai pada kabel baru (kabel existing/colo diabaikan); ekor kabel setelah FAT terakhir yang
  masih dalam batas loop (100 m / 2 bentang) menjadi WARNING; jumlah bentang dihitung sebagai bentang, bukan tiang.
- Alat 2: toleransi FAT melayang diambil dari profil.
- QC-01 grouping: FDT desain ini yang sudah tercatat di data jaringan existing terbaru (lokasi sama) atau di rekap kode
  tidak lagi dianggap "kelompok dipakai di tempat lain".
- Parameter profil baru beserta sumbernya; 54 uji otomatis.

## 3.5.0 – daftar kerja reviewer & kelengkapan audit
- `QC_APD_TEMUAN.xlsx`: sheet Ringkasan, Temuan (arti, tindakan, bukti, file sumber, tautan peta, pilihan status review yang dibaca kembali saat QC diulang), Kelengkapan input, Grouping FDT.
- Tabel kelengkapan data masukan di laporan HTML dan JSON.
- Setiap temuan berisi bukti, file sumber, lingkup jaringan dan lokasi.
- QC-01: kandidat grouping FDT dari jaringan existing (kelompok area, FDT terdekat, kode kandidat).
- Navigator QC: filter per aturan dan per lingkup Feeder/Distribution.
- Aturan yang datanya kurang tetap "Belum bisa dicek" walau hanya menambah catatan INFO.

## 3.4.1
Lolos pemindaian keamanan plugins.qgis.org (Bandit, detect-secrets, flake8, Qt6); metadata teks biasa.

## 3.4.0 – edisi publik
- Laporan HTML baru untuk alat 1–4: kalimat keputusan, jalur aturan, penjelasan "yang dicek / kenapa penting / yang
  dilakukan" per aturan, setiap temuan dalam bahasa sederhana dengan tautan peta, saring dan cari, huruf tertanam,
  mode gelap, siap cetak PDF.
- Tujuh aturan paket APD (QC-01..QC-07) dengan pemisahan lingkup Feeder/Distribution dan satu FDT logis lintas paket.
- Objek temuan memakai kode perangkat; nama proyek dari folder.
- Parameter profil baru beserta sumbernya; profil organisasi dapat disimpan di luar plugin.
- Teks dan profil netral; ikon KMZ tertanam; tautan peta OpenStreetMap.
- 42 uji otomatis termasuk skenario penerimaan S01–S10; CI dan rilis otomatis.

## 3.3.0
Alat 4 (QC paket desain), profil standar JSON bersumber, status review di Navigator QC, perbaikan hasil uji lapangan.
