# Building Brain Mobile

An Android and iOS field client for the same FastAPI workspace that serves Building Brain Web. The native screens use React Native and Expo. They connect to `backend/main.py` over HTTPS.

## Connect a phone

1. Run the web service using the [deployment instructions](../README.md#deploy-the-web-workspace). Choose **Connect phone** on the web to see the server address. Open its HTTPS address on your phone first. Check that the certificate is trusted and the workspace is yours.
2. Install the Android preview from the [Web and mobile workflow](https://github.com/cuzzaintit321/building-brain/actions/workflows/web-mobile.yml) or run a development build below. Choose a successful run, download the **Building-Brain-Android-preview** artifact and extract its APK. The preview targets ARM64 phones, uses a development signing key and expires from Actions after 14 days. A new build may require uninstalling the previous preview because each runner generates a fresh key.
3. Enter the HTTPS origin including a port if needed. Leave out paths such as `/api`. Enter the same workspace password you use on the web.
4. Choose a property. Use **Work orders** to open a ticket, start it and mark it complete. **Equipment** shows asset locations and models. **Scheduled** shows preventive maintenance and advances a task's due date when you mark it done. **Notes** adds text to the shared property history.
5. Look for **Connected**. Both clients check for changes every five seconds while active. Pull down on the phone or click **Refresh** on the web for an immediate update. The web app defers redraws during edits and AI chats.

The client sends the workspace password to the selected server at login and uses its signed session cookie for subsequent requests. Sign out while connected before handing over a device. This preview uses a single administrator account. Keep it on a trusted private network with HTTPS and use sample data for testing. It has no offline write queue, separate technician accounts or background synchronization.

## Build from source

Use Node.js 22 and the Android SDK with JDK 17, or macOS with Xcode for iOS. From this directory run

```sh
npm install
npm run typecheck
npm run android
```

Use `npm run ios` on macOS. For an Expo development session run `npm start` with a compatible SDK 54 client. Keep the server running independently. A physical phone needs a reachable hostname, since localhost on the phone refers to the phone itself.

The CI job exports the iOS JavaScript bundle and builds an Android preview. iOS signing and distribution require an Apple development environment. Neither platform has a store release.

## Cross-device check

Create a property in the browser. Add a ticket from the phone and wait for it to appear in the browser without refreshing. Assign the ticket on the web, then start it on the phone. The status update should preserve the new assignee. If another client has already changed the status, refresh before retrying. Finish by signing out of the phone and confirming the browser session remains active.
