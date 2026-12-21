-- | 식 트리의 LaTeX 출력. SymPy @sp.latex@ 관례에 가깝게 쓴다
-- (@\\frac@, @\\left(…\\right)@, @e^{…}@, @\\cosh^{2}{\\left(x \\right)}@, 그리스 문자, 아래첨자).
module Latex
  ( latex,
    symbolLatex,
  )
where

import Data.Char (isDigit)
import Data.Ratio (denominator, numerator)
import Data.Text (Text)
import Data.Text qualified as T
import Expr

latex :: Expr -> Text
latex = \case
  Num r -> numLatex r
  Flt v _ -> fltLatex v
  Const Pi -> "\\pi"
  Const E -> "e"
  Sym s -> symbolLatex s
  Add ts -> addLatex ts
  e@(Mul _) -> mulLatex e
  e@(Pow _ (Num r)) | r < 0 -> mulLatex e
  Pow b (Num r) | r == 1 / 2 -> "\\sqrt{" <> latex b <> "}"
  Pow b p -> powLatex b p
  Fn f x -> fnLatex f x

numLatex :: Rational -> Text
numLatex r
  | denominator r == 1 = showT (numerator r)
  | r < 0 = "- " <> numLatex (negate r)
  | otherwise = "\\frac{" <> showT (numerator r) <> "}{" <> showT (denominator r) <> "}"

-- | @6.022e23@ → @6.022 \\cdot 10^{23}@.
fltLatex :: Text -> Text
fltLatex v = case T.split (\c -> c == 'e' || c == 'E') v of
  [m, ex] -> m <> " \\cdot 10^{" <> T.dropWhile (== '+') ex <> "}"
  _ -> v

-- | 음수 항은 빼기로 쓰고, 첫 항이 음수면 양수 항을 앞으로 옮긴다.
addLatex :: [Expr] -> Text
addLatex ts =
  let ordered = case span negTerm ts of
        (negs@(_ : _), p : rest) -> p : negs <> rest
        _ -> ts
   in case ordered of
        [] -> "0"
        t : rest -> first t <> T.concat (map next rest)
  where
    first t = if negTerm t then "- " <> latex (negTerm' t) else latex t
    next t = if negTerm t then " - " <> latex (negTerm' t) else " + " <> latex t

negTerm :: Expr -> Bool
negTerm = \case
  Num r -> r < 0
  Mul (Num r : _) -> r < 0
  Flt v _ -> "-" `T.isPrefixOf` v
  _ -> False

negTerm' :: Expr -> Expr
negTerm' = \case
  Num r -> Num (negate r)
  Mul (Num r : ys)
    | r == -1 -> case ys of
        [y] -> y
        _ -> Mul ys
    | otherwise -> Mul (Num (negate r) : ys)
  Flt v d -> Flt (T.drop 1 v) d
  e -> e

-- | 곱. 음수 정수 지수의 인수는 분모로 보낸다.
mulLatex :: Expr -> Text
mulLatex e =
  let fs = case e of
        Mul xs -> xs
        x -> [x]
      c = product [r | Num r <- fs]
      others = [f | f <- fs, not (isNum f)]
      numer = [f | f <- others, not (inDenom f)]
      denom = [invert f | f <- others, inDenom f]
      p = abs (numerator c)
      q = denominator c
      numerT = joinFactors ([Num (fromInteger p) | p /= 1] <> numer)
      denT = joinFactors ([Num (fromInteger q) | q /= 1] <> denom)
      body
        | null denom && q == 1 = numerT
        | otherwise = "\\frac{" <> numerT <> "}{" <> denT <> "}"
   in (if c < 0 then "- " else "") <> body
  where
    inDenom = \case
      Pow _ (Num r) -> r < 0
      _ -> False
    invert = \case
      Pow b (Num r) | r == -1 -> b
      Pow b (Num r) -> Pow b (Num (negate r))
      x -> x

-- | 인수 목록. 하나뿐인 합은 괄호 없이(분자·분모 안), 여럿이면 합에 괄호.
joinFactors :: [Expr] -> Text
joinFactors = \case
  [] -> "1"
  [Add ts] -> addLatex ts
  fs -> T.intercalate " " (map factorLatex fs)
  where
    factorLatex = \case
      Add ts -> "\\left(" <> addLatex ts <> "\\right)"
      f -> latex f

powLatex :: Expr -> Expr -> Text
powLatex b p = case b of
  Fn f x | f `elem` [Sinh, Cosh, Tanh] -> "\\" <> fnName f <> "^{" <> ex <> "}{\\left(" <> latex x <> " \\right)}"
  Fn Log _ -> latex b <> "^{" <> ex <> "}"
  Fn Gamma _ -> latex b <> "^{" <> ex <> "}"
  Sym _ -> latex b <> "^{" <> ex <> "}"
  Const _ -> latex b <> "^{" <> ex <> "}"
  Num r | r >= 0, denominator r == 1 -> latex b <> "^{" <> ex <> "}"
  _ -> "\\left(" <> latex b <> "\\right)^{" <> ex <> "}"
  where
    ex = latex p

fnLatex :: Fn -> Expr -> Text
fnLatex f x = case f of
  Exp -> "e^{" <> latex x <> "}"
  Gamma -> "\\Gamma\\left(" <> latex x <> "\\right)"
  LogGamma -> "\\log{\\left(\\Gamma\\left(" <> latex x <> "\\right) \\right)}"
  Digamma -> "\\psi\\left(" <> latex x <> "\\right)"
  Trigamma -> "\\psi^{(1)}\\left(" <> latex x <> "\\right)"
  _ -> "\\" <> fnName f <> "{\\left(" <> latex x <> " \\right)}"

-- | 기호 이름. 첫 @_@ 뒤나 끝의 숫자는 아래첨자, 그리스 문자 이름은 명령으로.
symbolLatex :: Text -> Text
symbolLatex name =
  let (base, sub) = case T.breakOn "_" name of
        (b, s) | not (T.null s) -> (b, T.drop 1 s)
        _ ->
          let digits = T.takeWhileEnd isDigit name
              b = T.dropEnd (T.length digits) name
           in if T.null digits || T.null b then (name, "") else (b, digits)
   in greek base <> (if T.null sub then "" else "_{" <> greek sub <> "}")

greek :: Text -> Text
greek s
  | s `elem` lower || s `elem` upper || s == "hbar" = "\\" <> s
  | s == "lamda" = "\\lambda"
  | otherwise = s
  where
    lower =
      [ "alpha",
        "beta",
        "gamma",
        "delta",
        "epsilon",
        "zeta",
        "eta",
        "theta",
        "iota",
        "kappa",
        "lambda",
        "mu",
        "nu",
        "xi",
        "pi",
        "rho",
        "sigma",
        "tau",
        "upsilon",
        "phi",
        "chi",
        "psi",
        "omega"
      ]
    upper = ["Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega"]

isNum :: Expr -> Bool
isNum = \case
  Num _ -> True
  _ -> False

showT :: Integer -> Text
showT = T.pack . show
