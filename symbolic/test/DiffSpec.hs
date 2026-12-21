-- | 기호 미분 검사. 임의 식에서 기호 미분 = 수치 미분(중앙차분).
module DiffSpec (spec) where

import Data.Ratio ((%))
import Diff
import Expr
import Test.Hspec
import Test.QuickCheck hiding (Fn)
import TestUtil (eval, genSmooth)

spec :: Spec
spec = describe "기호 미분" $ do
  it "임의 식에서 기호 미분이 중앙차분과 맞는다" $
    withMaxSuccess 2000 $
      forAll genSmooth $ \e -> forAll (choose (0.3, 2.0)) $ \x0 ->
        let h = 1.0e-5
            f x = eval [("x", x), ("a", 0.7)] e
            numeric = (f (x0 + h) - f (x0 - h)) / (2 * h)
            symbolic = either (const (0 / 0)) (eval [("x", x0), ("a", 0.7)]) (diff "x" e)
            scale = maximum [1, abs (f x0), abs symbolic]
         in all ok [f x0, f (x0 + h), f (x0 - h), symbolic] && scale < 1.0e6 ==>
              counterexample (show (numeric, symbolic)) $
                abs (numeric - symbolic) <= 1.0e-4 * scale

  it "변수가 없는 식의 미분은 0" $
    diff "beta" (Fn LogGamma (Add [Sym "N", Num 1])) `shouldBe` Right (Num 0)

  it "계승의 연속 미분에서 디감마와 트라이감마를 사용한다" $ do
    let x = Add [Sym "N", Num 1]
        normalized = Add [Num 1, Sym "N"]
    diff "N" (Fn LogGamma x) `shouldBe` Right (Fn Digamma normalized)
    diff "N" (Fn Digamma x) `shouldBe` Right (Fn Trigamma normalized)
    diff "N" (Fn Gamma x) `shouldBe` Right (Mul [Fn Gamma normalized, Fn Digamma normalized])

  it "최소 정리: 0·1 제거, 숫자 계산, 합 펼치기" $ do
    tidy (Add [Num 1, Add [Sym "x", Num 2], Mul [Num 0, Sym "y"]]) `shouldBe` Add [Num 3, Sym "x"]
    tidy (Mul [Num 1, Sym "x", Pow (Sym "y") (Num 1)]) `shouldBe` Mul [Sym "x", Sym "y"]
    tidy (Pow (Num (2 % 3)) (Num (-2))) `shouldBe` Num (9 % 4)

  it "이준위계 ln Z = ln(1 + e^{−βε})에서 U = ε e^{−βε}/(1 + e^{−βε})" $ do
    let lnZ = Fn Log (Add [Num 1, Fn Exp (Mul [Num (-1), Sym "beta", Sym "epsilon"])])
        env b = [("beta", b), ("epsilon", 1.3)]
        expected b = 1.3 * exp (-(b * 1.3)) / (1 + exp (-(b * 1.3)))
        expectedCv b = (b * 1.3) ^ (2 :: Int) * exp (-(b * 1.3)) / (1 + exp (-(b * 1.3))) ^ (2 :: Int)
    case deriveThermo lnZ of
      Left err -> expectationFailure (show err)
      Right d -> do
        eval (env 0.8) (dU d) `shouldSatisfy` near (expected 0.8)
        eval (env 0.8) (dCv d) `shouldSatisfy` near (expectedCv 0.8)
        let u = eval (env 0.8) (dU d)
            f = eval (env 0.8) (dF d)
        eval (env 0.8) (dS d) `shouldSatisfy` near (0.8 * (u - f))
  where
    ok v = not (isNaN v || isInfinite v)
    near a b = abs (a - b) <= 1.0e-12 * max 1 (abs a)
