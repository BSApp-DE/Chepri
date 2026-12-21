from ninja import Schema


class ChallengeParametersSchema(Schema):
    algorithm: str
    nonce: str
    salt: str
    cost: int
    keyLength: int
    keyPrefix: str
    keySignature: str | None = None
    expiresAt: int | None = None


class ChallengeSchema(Schema):
    parameters: ChallengeParametersSchema
    signature: str
