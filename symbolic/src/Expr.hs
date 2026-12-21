-- | 층 사이 식 트리(schema/expr.schema.json)의 Haskell 자료형.
module Expr
  ( Expr (..),
    Const (..),
    Fn (..),
    constName,
    constFromName,
    fnName,
    fnFromName,
  )
where

import Data.Text (Text)

-- | 이름 있는 상수.
data Const = Pi | E
  deriving (Eq, Ord, Show, Enum, Bounded)

-- | 1항 함수. 감마 계열은 계승을 연속적으로 미분하는 데 사용한다.
data Fn = Exp | Log | Sinh | Cosh | Tanh | LogGamma | Gamma | Digamma | Trigamma
  deriving (Eq, Ord, Show, Enum, Bounded)

data Expr
  = -- | 유리수(기약분수).
    Num Rational
  | -- | 부동소수. 10진 문자열을 입력 그대로 두고, 유효 자릿수(@dps@)는 선택.
    Flt Text (Maybe Int)
  | Const Const
  | -- | 기호. 온도 변수 @beta@와 파라미터 이름.
    Sym Text
  | -- | n항 합(2항 이상).
    Add [Expr]
  | -- | n항 곱(2항 이상).
    Mul [Expr]
  | -- | 밑, 지수.
    Pow Expr Expr
  | Fn Fn Expr
  deriving (Eq, Ord, Show)

constName :: Const -> Text
constName Pi = "pi"
constName E = "e"

constFromName :: Text -> Maybe Const
constFromName n = lookup n [(constName c, c) | c <- [minBound .. maxBound]]

fnName :: Fn -> Text
fnName f = case f of
  Exp -> "exp"
  Log -> "log"
  Sinh -> "sinh"
  Cosh -> "cosh"
  Tanh -> "tanh"
  LogGamma -> "loggamma"
  Gamma -> "gamma"
  Digamma -> "digamma"
  Trigamma -> "trigamma"

fnFromName :: Text -> Maybe Fn
fnFromName n = lookup n [(fnName f, f) | f <- [minBound .. maxBound]]
