import { initializeApp } from "firebase/app"
import { getAuth, connectAuthEmulator, GoogleAuthProvider, setPersistence, browserLocalPersistence } from "firebase/auth"
import { getFirestore, connectFirestoreEmulator } from "firebase/firestore"

// Firebase config — replace with your project values from Firebase Console
// Go to: console.firebase.google.com → Create project → Authentication → Enable Google Sign-In
// Then: Project Settings → General → Your apps → Web app → Config
const firebaseConfig = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY || "",
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN || "",
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID || "",
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET || "",
  messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID || "",
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID || "",
}

const app = initializeApp(firebaseConfig)
export const auth = getAuth(app)
export const db = getFirestore(app)

// Local testing only: NEXT_PUBLIC_FIREBASE_EMULATOR=1 sends auth and Firestore
// traffic to the emulators, so tests never touch the real project.
if (process.env.NEXT_PUBLIC_FIREBASE_EMULATOR === "1") {
  connectAuthEmulator(auth, "http://127.0.0.1:9099", { disableWarnings: true })
  connectFirestoreEmulator(db, "127.0.0.1", 8080)
}

// Standard persistent sign-in (survives tab close). Users sign out explicitly;
// the previous session-only persistence logged users out on every tab close.
setPersistence(auth, browserLocalPersistence)
export const googleProvider = new GoogleAuthProvider()
export default app
