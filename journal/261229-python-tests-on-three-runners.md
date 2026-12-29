# The Python tests run on three runners in CI

One job ran all Python tests, and it took 16 to 28 minutes. Every merge waited for it twice: on the pull request, and on `main` before the server could install. John asked why an install took that long, and said yes to a split. [development.md](../docs/development.md) §2 says how it works now.

1. **Every third test, in the order pytest collects them.** One full run on a Mac gave each test's time. By position the three parts came to 1,819, 1,768 and 1,549 seconds. By file they came to 1,841, 2,012 and 1,284.
2. **No new package.** `pytest-split` balances by a file of stored durations, which somebody has to keep fresh. The position needs none, and the option is a few lines in `tests/sharding.py`.
3. **The required check is still called `checks`.** Branch protection names it. It now passes only when the lint job and all three parts passed, and it holds their coverage together to the floor.
4. **The number of parts comes from the matrix.** Written twice, it could go wrong in one place, and a part of the tests would stop running with every check green.
