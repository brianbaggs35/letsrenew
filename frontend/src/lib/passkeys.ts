type CredentialDescriptorJSON = Omit<PublicKeyCredentialDescriptor, "id"> & { id: string };

export type RegistrationOptionsJSON = Omit<
  PublicKeyCredentialCreationOptions,
  "challenge" | "user" | "excludeCredentials"
> & {
  challenge: string;
  user: Omit<PublicKeyCredentialCreationOptions["user"], "id"> & { id: string };
  excludeCredentials?: CredentialDescriptorJSON[] | null;
};

export type AuthenticationOptionsJSON = Omit<
  PublicKeyCredentialRequestOptions,
  "challenge" | "allowCredentials"
> & {
  challenge: string;
  allowCredentials?: CredentialDescriptorJSON[] | null;
};

function decodeBase64Url(value: string): ArrayBuffer {
  const binary = atob(value.replaceAll("-", "+").replaceAll("_", "/"));
  const bytes = Uint8Array.from(binary, (character) => character.codePointAt(0)!);
  return bytes.buffer;
}

function encodeBase64Url(value: ArrayBuffer): string {
  const bytes = new Uint8Array(value);
  let binary = "";
  for (const byte of bytes) binary += String.fromCodePoint(byte);
  return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

function publicKeyCredential(value: Credential | null): PublicKeyCredential {
  if (value?.type !== "public-key") {
    throw new Error("No passkey was returned by the browser.");
  }
  return value as PublicKeyCredential;
}

function isAttestationResponse(
  response: AuthenticatorResponse,
): response is AuthenticatorAttestationResponse {
  return "attestationObject" in response;
}

function isAssertionResponse(
  response: AuthenticatorResponse,
): response is AuthenticatorAssertionResponse {
  return "authenticatorData" in response && "signature" in response;
}

function serializeCredential(credential: PublicKeyCredential) {
  const response = credential.response;
  const serializedResponse: Record<string, unknown> = {
    clientDataJSON: encodeBase64Url(response.clientDataJSON),
  };
  if (isAttestationResponse(response)) {
    serializedResponse.attestationObject = encodeBase64Url(response.attestationObject);
    serializedResponse.transports = response.getTransports();
  } else if (isAssertionResponse(response)) {
    serializedResponse.authenticatorData = encodeBase64Url(response.authenticatorData);
    serializedResponse.signature = encodeBase64Url(response.signature);
    serializedResponse.userHandle = response.userHandle
      ? encodeBase64Url(response.userHandle)
      : null;
  } else {
    throw new Error("The browser returned an unsupported passkey response.");
  }
  return {
    id: credential.id,
    rawId: encodeBase64Url(credential.rawId),
    type: credential.type,
    authenticatorAttachment: credential.authenticatorAttachment,
    response: serializedResponse,
  };
}

export function supportsPasskeys(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof navigator.credentials?.create === "function" &&
    typeof navigator.credentials?.get === "function"
  );
}

export async function createPasskeyCredential(options: RegistrationOptionsJSON) {
  const credential = await navigator.credentials.create({
    publicKey: {
      ...options,
      challenge: decodeBase64Url(options.challenge),
      user: { ...options.user, id: decodeBase64Url(options.user.id) },
      excludeCredentials: options.excludeCredentials?.map((descriptor) => ({
        ...descriptor,
        id: decodeBase64Url(descriptor.id),
      })),
    },
  });
  return serializeCredential(publicKeyCredential(credential));
}

export async function getPasskeyCredential(options: AuthenticationOptionsJSON) {
  const credential = await navigator.credentials.get({
    publicKey: {
      ...options,
      challenge: decodeBase64Url(options.challenge),
      allowCredentials: options.allowCredentials?.map((descriptor) => ({
        ...descriptor,
        id: decodeBase64Url(descriptor.id),
      })),
    },
  });
  return serializeCredential(publicKeyCredential(credential));
}
