// Firestore security-rules tests (emulator only; no real project is touched).
// Run: npm --prefix tests/firestore test
import { readFileSync } from "node:fs"
import { after, before, beforeEach, test } from "node:test"
import { assertFails, assertSucceeds, initializeTestEnvironment } from "@firebase/rules-unit-testing"
import { deleteDoc, doc, getDoc, setDoc, updateDoc } from "firebase/firestore"

let env

before(async () => {
  env = await initializeTestEnvironment({
    projectId: "demo-marketvalve",
    firestore: { rules: readFileSync(new URL("../../firestore.rules", import.meta.url), "utf8") },
  })
})

after(async () => {
  await env?.cleanup()
})

beforeEach(async () => {
  await env.clearFirestore()
})

const alice = () => env.authenticatedContext("alice").firestore()
const bob = () => env.authenticatedContext("bob").firestore()
const anon = () => env.unauthenticatedContext().firestore()
const valid = { items: [{ symbol: "INFY", qty: 1 }], updatedAt: 1 }

test("owner can create, read, update and delete own data", async () => {
  const ref = doc(alice(), "users/alice/data/portfolio")
  await assertSucceeds(setDoc(ref, valid))
  await assertSucceeds(getDoc(ref))
  await assertSucceeds(updateDoc(ref, { items: [], updatedAt: 2 }))
  await assertSucceeds(deleteDoc(ref))
})

test("chat history document with 100 messages is allowed", async () => {
  const items = Array.from({ length: 100 }, (_, i) => ({ role: i % 2 ? "assistant" : "user", content: `m${i}` }))
  await assertSucceeds(setDoc(doc(alice(), "users/alice/data/chat_main"), { items, updatedAt: 1 }))
})

test("other users cannot read or write someone else's data", async () => {
  await env.withSecurityRulesDisabled(async ctx => {
    await setDoc(doc(ctx.firestore(), "users/alice/data/portfolio"), valid)
  })
  await assertFails(getDoc(doc(bob(), "users/alice/data/portfolio")))
  await assertFails(setDoc(doc(bob(), "users/alice/data/portfolio"), valid))
  await assertFails(deleteDoc(doc(bob(), "users/alice/data/portfolio")))
})

test("signed-out callers are denied", async () => {
  await assertFails(getDoc(doc(anon(), "users/alice/data/portfolio")))
  await assertFails(setDoc(doc(anon(), "users/alice/data/portfolio"), valid))
})

test("unexpected fields are rejected", async () => {
  await assertFails(setDoc(doc(alice(), "users/alice/data/portfolio"), { ...valid, isAdmin: true }))
})

test("items must be a list of at most 500 entries", async () => {
  const ref = doc(alice(), "users/alice/data/portfolio")
  await assertFails(setDoc(ref, { items: "not-a-list", updatedAt: 1 }))
  await assertFails(setDoc(ref, { items: Array.from({ length: 501 }, () => 1), updatedAt: 1 }))
  await assertSucceeds(setDoc(ref, { items: Array.from({ length: 500 }, () => 1), updatedAt: 1 }))
})

test("paths outside users/{uid}/data are denied, even for the owner", async () => {
  await assertFails(setDoc(doc(alice(), "users/alice"), valid))
  await assertFails(setDoc(doc(alice(), "users/alice/other/x"), valid))
  await assertFails(getDoc(doc(alice(), "public/stats")))
})
