// Passkeys in the browser: turn the server's JSON options into WebAuthn calls and the results back into JSON.
const fromB64u = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), (c) => c.charCodeAt(0))
const toB64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

export const passkeysSupported = () => typeof window !== 'undefined' && !!window.PublicKeyCredential

function friendly(e) {
  if (e?.name === 'NotAllowedError') return new Error('The passkey request was cancelled or timed out. Try again.')
  if (e?.name === 'InvalidStateError') return new Error('This device already has a passkey for this account.')
  if (e?.name === 'NotSupportedError') return new Error('This device cannot create a passkey. Use a phone or laptop with a fingerprint, face or PIN lock.')
  return e
}

export async function createPasskey(options) {
  if (!passkeysSupported()) throw new Error('This browser does not support passkeys.')
  const publicKey = {
    ...options,
    challenge: fromB64u(options.challenge),
    user: { ...options.user, id: fromB64u(options.user.id) },
    excludeCredentials: (options.excludeCredentials ?? []).map((c) => ({ ...c, id: fromB64u(c.id) })),
  }
  let cred
  try { cred = await navigator.credentials.create({ publicKey }) } catch (e) { throw friendly(e) }
  return {
    id: cred.id, rawId: toB64u(cred.rawId), type: cred.type, authenticatorAttachment: cred.authenticatorAttachment,
    clientExtensionResults: cred.getClientExtensionResults(),
    response: {
      clientDataJSON: toB64u(cred.response.clientDataJSON), attestationObject: toB64u(cred.response.attestationObject),
      transports: cred.response.getTransports?.() ?? [],
    },
  }
}

export async function signInWithPasskey(options) {
  if (!passkeysSupported()) throw new Error('This browser does not support passkeys.')
  const publicKey = {
    ...options,
    challenge: fromB64u(options.challenge),
    allowCredentials: (options.allowCredentials ?? []).map((c) => ({ ...c, id: fromB64u(c.id) })),
  }
  let cred
  try { cred = await navigator.credentials.get({ publicKey }) } catch (e) { throw friendly(e) }
  return {
    id: cred.id, rawId: toB64u(cred.rawId), type: cred.type, authenticatorAttachment: cred.authenticatorAttachment,
    clientExtensionResults: cred.getClientExtensionResults(),
    response: {
      clientDataJSON: toB64u(cred.response.clientDataJSON), authenticatorData: toB64u(cred.response.authenticatorData),
      signature: toB64u(cred.response.signature), userHandle: cred.response.userHandle ? toB64u(cred.response.userHandle) : null,
    },
  }
}
