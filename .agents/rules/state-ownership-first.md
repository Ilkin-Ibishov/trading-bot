---
trigger: always_on
---

When stateful runtime logic is introduced (locks, queues, deques, caches, timestamps), explicitly define:

* owner module
* lock ownership
* mutation authority
* failure mode

before implementation.
