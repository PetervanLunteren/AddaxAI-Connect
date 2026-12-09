# Upload an SD card

Photos from an SD card go through the same analysis as the photos a camera sends over 4G. They never trigger species alerts, and they don't slow down the live cameras. Project admins find it under Admin tools, Bulk upload.

## Upload a folder

1. Click Bulk upload. Or open a site on the Sites page and click Upload, then that site is already chosen.
2. Drop the folder from the SD card in the window, or click to pick it. One upload holds the photos of one camera. A card with several folders goes up in one go when you drop the folder that holds them, or all of them together.
3. Check the numbers and the sample photos. A camera the app knows is found from its photos. For any other camera, pick the site where the photos were taken. If you keep a list of your cameras, also pick the camera, or add it with New camera. Only cameras that never sent photos themselves are listed. Without a camera the photos still get their site, and their camera reads "Not known".
4. Click Upload and keep the tab open until the upload is done. You stay logged in while it runs.

Then the analysis runs on the server and you can close the tab. When the job is done, click it and choose Review in curation to check the results. A click on any upload shows its details and what you can do with it. An upload takes JPEG photos of up to 50 MB each, up to 20,000 at a time.

## Several cards

You don't have to wait for one upload before you add the next. A folder you add while another one uploads waits in line, and the uploads go up one at a time in the order you added them. Click a waiting folder and choose Remove to take it out of the line before it starts.

- Keep the tab open until the last upload is done. Closing it drops the folders that still wait.
- Keep each card in the reader until its upload is done, or copy the cards to your computer first.
- A login lasts a day. Log in again before you start a long line.

When the server can't start an upload, for example because its disk is full, the line stops and the page says why. Continue tries again. A project holds up to 50 uploads waiting for analysis, and the analysis of many full cards takes days.

## Already in the project

A photo is already in the project when the same file is there, or when the camera already sent it over 4G as a smaller copy under another name. These photos are left out, so the 4G photo and its alerts stay as they are. You can upload a card again without making doubles, only the new photos go up.

## Why photos are skipped

Before the upload, the Review upload step warns about photos without a date or that can't be read, and those don't go up. After the analysis, the job says how many photos were skipped and why, and Log gives the list per photo. A photo without a location is not skipped. It gets the site the camera has on that day, and if the camera has none, it shows in Needs attention, see [a camera without GPS](sites-and-deployments.md#a-camera-without-gps). Skipped from an unknown camera means the photo comes from another camera model than the rest of the folder, so upload each camera on its own. Skipped as unreadable means the file is damaged. When the Review upload step says photos can't be opened, copy the folder to your computer and pick that copy. The browser can't read files that are only online in OneDrive, iCloud or Google Drive, or that are on a network drive.

## When an upload stops

When files don't arrive, for example because the connection drops, the upload pauses and the next one in line starts. Click the paused job, choose Resume and pick the same folder again, and only the missing files go up. A paused upload waits 7 days, then it fails. Stop ends a job at any time, and photos that were already analysed stay in the project.
