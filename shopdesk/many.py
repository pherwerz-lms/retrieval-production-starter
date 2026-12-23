"""100,000 vectors of 384 numbers, the same on every computer: whole numbers from a fixed seed, in 1,000 loose groups. Module 7."""

import numpy as np

ROWS, SIZE, GROUPS, SEED = 100_000, 384, 1_000, 7
HEADER, END = b"PGCOPY\n\xff\r\n\x00" + bytes(8), b"\xff\xff"


def vectors(rows=ROWS):
    """Groups, because real texts come in groups too. In evenly spread points, no point is near another."""
    numbers = np.random.Generator(np.random.PCG64(SEED))
    middles = numbers.integers(-8, 9, (GROUPS, SIZE), dtype=np.int16)
    for start in range(0, rows, 10_000):
        group = numbers.integers(0, GROUPS, 10_000)
        yield start, (middles[group] + numbers.integers(-16, 17, (10_000, SIZE), dtype=np.int16)).astype(">f4")


def queries(count=100):
    """Points near a group, which are not in the table."""
    numbers = np.random.Generator(np.random.PCG64(SEED))
    middles = numbers.integers(-8, 9, (GROUPS, SIZE), dtype=np.int16)
    other = np.random.Generator(np.random.PCG64(SEED + 1))
    return middles[other.integers(0, GROUPS, count)] + other.integers(-16, 17, (count, SIZE), dtype=np.int16)


def load(owner, rows=ROWS):
    """COPY in the binary format, the fastest way in."""
    owner.execute("DROP TABLE IF EXISTS many")
    owner.execute(f"CREATE TABLE many (id int, embedding vector({SIZE}))")
    ids = np.dtype([("fields", ">i2"), ("a", ">i4"), ("id", ">i4"), ("b", ">i4"), ("size", ">i2"), ("zero", ">i2"), ("vector", ">f4", SIZE)])
    with owner.cursor().copy("COPY many FROM STDIN (FORMAT binary)") as copy:
        copy.write(HEADER)
        for start, block in vectors(rows):
            packed = np.zeros(len(block), ids)
            packed["fields"], packed["a"], packed["b"], packed["size"] = 2, 4, 4 + 4 * SIZE, SIZE
            packed["id"], packed["vector"] = np.arange(start + 1, start + 1 + len(block)), block
            copy.write(packed.tobytes())
        copy.write(END)
    owner.execute("GRANT SELECT ON many TO shop_app")
    return owner.execute("SELECT count(*) FROM many").fetchone()[0]


def as_text(vector):
    return "[" + ",".join(str(number) for number in vector) + "]"
