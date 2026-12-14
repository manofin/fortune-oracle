; Run with z3. Each query asks for a counterexample; all five should be unsat.
(set-logic QF_LIA)

; A pair on the 60-step cycle always has equal index parity.
(declare-const n Int)
(push)
(assert (distinct (mod (mod n 10) 2) (mod (mod n 12) 2)))
(check-sat)
(pop)

; Every same-parity pair has a representative. Use the explicit CRT witness.
(declare-const stem Int)
(declare-const branch Int)
(define-fun witness () Int (+ branch (* 12 (mod (div (- stem branch) 2) 5))))
(push)
(assert (and (<= 0 stem) (< stem 10) (<= 0 branch) (< branch 12)
             (= (mod stem 2) (mod branch 2))))
(assert (not (and (<= 0 witness) (< witness 60)
                  (= (mod witness 10) stem) (= (mod witness 12) branch))))
(check-sat)
(pop)

; No two different positions in the same cycle can encode the same pillar.
(declare-const m Int)
(push)
(assert (and (<= 0 n) (< n 60) (<= 0 m) (< m 60) (distinct m n)
             (= (mod m 10) (mod n 10)) (= (mod m 12) (mod n 12))))
(check-sat)
(pop)

; A year age cannot match both an earlier and a later validated dayun interval.
(declare-const birth Int)
(declare-const age Int)
(declare-const first-start Int)
(declare-const first-end Int)
(declare-const later-start Int)
(declare-const later-end Int)
(push)
(assert (and (<= first-start first-end) (< first-end later-start) (<= later-start later-end)))
(assert (and (<= (- first-start birth) age) (<= age (- first-end birth))
             (<= (- later-start birth) age) (<= age (- later-end birth))))
(check-sat)
(pop)

; Inductive step for one identity's live fixed window, under the limiter's lock.
; New windows start at zero admissions. Only an admitted request increments.
(declare-const budget Int)
(declare-const count-before Int)
(declare-const new-window Bool)
(define-fun used () Int (ite new-window 0 count-before))
(define-fun count-after () Int (ite (>= used budget) used (+ used 1)))
(push)
(assert (and (>= budget 1) (<= 0 count-before) (<= count-before budget)))
(assert (not (and (<= 0 count-after) (<= count-after budget))))
(check-sat)
(pop)
