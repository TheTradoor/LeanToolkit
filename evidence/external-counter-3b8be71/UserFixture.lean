import Examples.Counter

namespace UserFixture

-- Execute the upstream implementation without rewriting its state transition.
def entrypoint := Examples.Counter.entrypoint

end UserFixture
