import { doc, getDoc, setDoc } from "firebase/firestore"
import { db } from "./firebase"

/**
 * Saves a list at users/{uid}/data/{collection}, with a copy in localStorage
 * so it also works offline. Returns false when only the local copy was saved.
 */
export async function saveUserData(uid: string, collection: string, data: unknown[]): Promise<boolean> {
  localStorage.setItem(`mv_${uid}_${collection}`, JSON.stringify(data))
  try {
    // Firestore rejects `undefined` values; a JSON round trip drops those keys.
    const items = JSON.parse(JSON.stringify(data))
    await setDoc(doc(db, "users", uid, "data", collection), { items, updatedAt: new Date().toISOString() })
    return true
  } catch (e) {
    console.warn("Firestore save failed (kept the local copy):", e)
    return false
  }
}

/**
 * Loads a list from Firestore, or the local copy when Firestore cannot be
 * reached. Throws when neither can be read: returning an empty list then would
 * let the next save overwrite the user's data.
 */
export async function loadUserData(uid: string, collection: string): Promise<any[] | null> {
  const localKey = `mv_${uid}_${collection}`
  try {
    const snap = await getDoc(doc(db, "users", uid, "data", collection))
    if (snap.exists()) {
      const data = snap.data().items
      localStorage.setItem(localKey, JSON.stringify(data))
      return data
    }
  } catch (e) {
    const local = localStorage.getItem(localKey)
    if (local === null) throw e
    console.warn("Firestore load failed (using the local copy):", e)
  }
  const local = localStorage.getItem(localKey)
  return local ? JSON.parse(local) : null
}
