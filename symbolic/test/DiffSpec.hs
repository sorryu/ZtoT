-- | 기호 미분 검사. 임의 식에서 기호 미분 = 수치 미분(중앙차분).
module DiffSpec (spec) where

import Data.Maybe (fromMaybe)
import Data.Ratio ((%))
import Data.Text (Text)
import Data.Text qualified as T
import Diff
import Expr
import Test.Hspec
import Test.QuickCheck hiding (Fn)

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

  it "온도에 의존하는 감마 함수는 거부" $
    diff "beta" (Fn Gamma (Sym "beta")) `shouldSatisfy` either (const True) (const False)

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

-- | 수치 평가(검사 전용).
eval :: [(Text, Double)] -> Expr -> Double
eval env = go
  where
    go = \case
      Num r -> fromRational r
      Flt v _ -> read (T.unpack v)
      Const Pi -> pi
      Const E -> exp 1
      Sym s -> fromMaybe (error ("값 없는 기호: " <> T.unpack s)) (lookup s env)
      Add xs -> sum (map go xs)
      Mul xs -> product (map go xs)
      Pow b p -> go b ** go p
      Fn f x -> fn f (go x)
    fn = \case
      Exp -> exp
      Log -> log
      Sinh -> sinh
      Cosh -> cosh
      Tanh -> tanh
      LogGamma -> error "검사에서 쓰지 않음"
      Gamma -> error "검사에서 쓰지 않음"

-- | 정의역 밖으로 잘 나가지 않는 매끄러운 식. 로그와 실수 지수의 밑은 양수 식만 받는다.
genSmooth :: Gen Expr
genSmooth = sized (go . min 12)
  where
    go :: Int -> Gen Expr
    go 0 = leaf
    go n =
      frequency
        [ (2, leaf),
          (2, Add <$> two (go (n `div` 2))),
          (2, Mul <$> two (go (n `div` 2))),
          (1, (\b k -> Pow b (Num k)) <$> go (n `div` 2) <*> elements [-2, -1, 2, 3]),
          (1, Pow <$> positive (n `div` 2) <*> go (n `div` 2)),
          (1, Pow <$> positive (n `div` 2) <*> elements [Num (1 % 2), Num (-(3 % 2)), Flt "0.25" Nothing]),
          (1, Fn Log <$> positive (n - 1)),
          (2, Fn <$> elements [Exp, Sinh, Cosh, Tanh] <*> scaled (n - 1))
        ]
    two g = (\a b -> [a, b]) <$> g <*> g
    -- 지수 함수가 넘치지 않게 인자를 줄인다.
    scaled n = (\x -> Mul [Num (1 % 2), x]) <$> go n
    positive n = oneof [Fn Exp <$> scaled n, (\x -> Add [Num 2, Fn Cosh x]) <$> scaled n, pure (Sym "x")]
    leaf =
      oneof
        [ pure (Sym "x"),
          pure (Sym "a"),
          pure (Const Pi),
          Num <$> elements [-3, -(1 % 2), 1, 2, 5 % 3],
          pure (Flt "0.5" (Just 15))
        ]
