-- | 식 정리·LaTeX 검사. 모든 변형이 값을 바꾸지 않는지(임의 식), 예제의 표시 꼴, LaTeX 관례.
module SimplifySpec (spec) where

import Diff
import Display
import Expr
import Latex
import Simplify
import Test.Hspec
import Test.QuickCheck hiding (Fn)
import TestUtil (eval, genSmooth)

spec :: Spec
spec = do
  describe "식 정리는 값을 바꾸지 않는다" $ do
    mapM_
      preserves
      [ ("canon", canon),
        ("hyper", hyper),
        ("refold", refold . canon),
        ("posExp", posExp . canon),
        ("expToHyper", expToHyper . canon),
        ("logCombine", logCombine . canon),
        ("expandLog", expandLog . canon),
        ("best", best)
      ]

    it "임의 ln Z의 표시용 F·U·S·Cv가 유도한 값과 같다" $
      withMaxSuccess 500 $
        forAll (subst "x" (Sym "beta") <$> genSmooth) $ \lnZ -> forAll (choose (0.3, 2.0)) $ \b ->
          case deriveThermo lnZ of
            Left _ -> discard
            Right d ->
              let shown = displayForms lnZ (dU d) (dCv d)
                  at = eval [("beta", b), ("a", 0.7)]
                  pairs = [(dF d, sF shown), (dU d, sU shown), (dS d, sS shown), (dCv d, sCv shown)]
                  vals = [(at e, at s) | (e, s) <- pairs]
                  -- 미분식이 길면 Double 계산에서 자릿수가 모두 사라지기도 한다(mpmath 50자리로는
                  -- 맞음을 확인함). 원래 Cv가 U의 중앙차분과 안 맞는 경우는 비교에서 뺀다.
                  h = 1.0e-5
                  cvFd = negate (b * b * (eval [("beta", b + h), ("a", 0.7)] (dU d) - eval [("beta", b - h), ("a", 0.7)] (dU d)) / (2 * h))
                  wellConditioned = abs (at (dCv d) - cvFd) <= 1.0e-4 * max 1 (abs cvFd)
               in all (\(e, _) -> ok e && abs e < 1.0e6) vals
                    && not (any (overflows at . fst) pairs)
                    && wellConditioned
                    ==> counterexample (show vals)
                    $ and [close e v || (not (ok v) && overflows at sh) | ((e, v), (_, sh)) <- zip vals pairs]

  describe "정규형" $ do
    it "같은 항 묶기·지수 합치기·기본 규칙" $ do
      canon (Add [Mul [Num 2, x], Mul [Num 3, x]]) `shouldBe` Mul [Num 5, x]
      canon (Mul [Fn Exp a, Fn Exp x]) `shouldBe` Fn Exp (Add [a, x])
      canon (Fn Log (Fn Exp x)) `shouldBe` x
      canon (Fn Exp (Mul [Num 2, Fn Log x])) `shouldBe` Pow x (Num 2)
      canon (Fn Sinh (Mul [Num (-1), x])) `shouldBe` Mul [Num (-1), Fn Sinh x]
      canon (Mul [Num 2, Add [x, a]]) `shouldBe` Add [Mul [Num 2, a], Mul [Num 2, x]]

    it "cosh² − sinh² = 1을 써서 통분·약분한다" $
      hyper (Add [Num 1, Mul [Num (-1), Pow (Fn Sinh x) (Num 2), Pow (Fn Cosh x) (Num (-2))]])
        `shouldBe` Pow (Fn Cosh x) (Num (-2))

    it "sinh/cosh를 tanh로 접는다" $
      refold (canon (Mul [Fn Sinh x, Pow (Fn Cosh x) (Num (-1))])) `shouldBe` Fn Tanh x

  describe "예제의 표시 꼴" $ do
    let b = Sym "beta"
        twoLevel = Fn Log (Add [Num 1, Fn Exp (Mul [Num (-1), b, Sym "epsilon"])])
        paramagnet = Mul [Sym "N", Add [Fn Log (Fn Cosh (Mul [Sym "B", b, Sym "mu"])), Fn Log (Num 2)]]
        shownOf lnZ = either (error . show) (\d -> displayForms lnZ (dU d) (dCv d)) (deriveThermo lnZ)
    it "이준위계 U = ε/(e^{βε} + 1)" $
      latex (sU (shownOf twoLevel)) `shouldBe` "\\frac{\\epsilon}{e^{\\beta \\epsilon} + 1}"
    it "이준위계 U를 T로 쓰면 β = 1/T" $
      render "T" (sU (shownOf twoLevel)) `shouldBe` "\\frac{\\epsilon}{e^{\\frac{\\epsilon}{T}} + 1}"
    it "상자성체 U = −BNμ tanh(Bβμ), Cv = B²Nβ²μ²/cosh²(Bβμ)" $ do
      latex (sU (shownOf paramagnet)) `shouldBe` "- B N \\mu \\tanh{\\left(B \\beta \\mu \\right)}"
      latex (sCv (shownOf paramagnet))
        `shouldBe` "\\frac{B^{2} N \\beta^{2} \\mu^{2}}{\\cosh^{2}{\\left(B \\beta \\mu \\right)}}"
    it "상자성체 F = −N log(2 cosh(Bβμ))/β" $
      latex (sF (shownOf paramagnet))
        `shouldBe` "- \\frac{N \\log{\\left(2 \\cosh{\\left(B \\beta \\mu \\right)} \\right)}}{\\beta}"

  describe "LaTeX" $ do
    it "기호 이름: 그리스 문자, 아래첨자, 끝 숫자" $ do
      map symbolLatex ["epsilon", "hbar", "E_0", "omega_0", "k_B", "a1", "V"]
        `shouldBe` ["\\epsilon", "\\hbar", "E_{0}", "\\omega_{0}", "k_{B}", "a_{1}", "V"]
    it "분수·부호·괄호·함수 거듭제곱" $ do
      latex (Mul [Num (-(1 / 2)), x, Pow a (Num (-1))]) `shouldBe` "- \\frac{x}{2 a}"
      latex (Pow (Add [Fn Exp x, Num 1]) (Num (-1))) `shouldBe` "\\frac{1}{e^{x} + 1}"
      latex (Pow (Fn Sinh x) (Num 2)) `shouldBe` "\\sinh^{2}{\\left(x \\right)}"
      latex (Mul [Num 2, Add [Fn Cosh x, Num (-1)]]) `shouldBe` "2 \\left(\\cosh{\\left(x \\right)} - 1\\right)"
      latex (Pow x (Num (1 / 2))) `shouldBe` "\\sqrt{x}"
      latex (Add [Mul [Num (-1), x], a]) `shouldBe` "a - x"
      latex (Flt "6.022e23" Nothing) `shouldBe` "6.022 \\cdot 10^{23}"
  where
    x = Sym "x"
    a = Sym "a"

-- | 변형 전후의 값이 같은지(임의 식, x ∈ [0.3, 2], a = 0.7).
preserves :: (String, Expr -> Expr) -> Spec
preserves (name, t) =
  it name $
    withMaxSuccess 1000 $
      forAll genSmooth $ \e -> forAll (choose (0.3, 2.0)) $ \x0 ->
        let at = eval [("x", x0), ("a", 0.7)]
            v0 = at e
            v1 = at (t e)
         in ok v0 && abs v0 < 1.0e6 && not (overflows at e) ==>
              counterexample (show (t e, v0, v1)) (close v0 v1 || (not (ok v1) && overflows at (t e)))

-- | 부분식 중 Double 범위를 넘는 것이 있는지(@tanh@를 @sinh/cosh@로 풀면 큰 인자에서 넘친다).
overflows :: (Expr -> Double) -> Expr -> Bool
overflows at e = isInfinite (at e) || any (overflows at) (children e)
  where
    children = \case
      Add xs -> xs
      Mul xs -> xs
      Pow b p -> [b, p]
      Fn _ y -> [y]
      _ -> []

ok :: Double -> Bool
ok v = not (isNaN v || isInfinite v)

-- | 통분·전개에서 생기는 반올림 오차를 감안한 비교.
close :: Double -> Double -> Bool
close u v = abs (u - v) <= 1.0e-7 * maximum [1, abs u, abs v]
