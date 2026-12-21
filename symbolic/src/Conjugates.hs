module Conjugates (deriveConjugates) where

import Data.Map.Strict (Map)
import Data.Map.Strict qualified as Map
import Data.Text (Text)
import Diff (Derived (..), DiffError, beta, deriveThermo, diff)
import Expr
import Simplify (canon)

-- | 공액량의 부호는 요청한 역할이 결정한다. 부피를 지정하면 상태량도 유도한다.
deriveConjugates ::
  Expr -> Map Text Integer -> Maybe Text -> Either DiffError (Map Text Expr, Map Text Expr)
deriveConjugates lnZ signs volume = do
  conjugates <- Map.traverseWithKey conjugate signs
  derived <- case volume >>= (\v -> (v,) <$> Map.lookup v conjugates) of
    Nothing -> pure Map.empty
    Just (v, p) -> pressureDerived lnZ v p
  pure (conjugates, derived)
  where
    conjugate name sign = do
      derivative <- diff name lnZ
      pure (canon (Mul [Num (fromInteger sign), Pow (Sym beta) (Num (-1)), derivative]))

pressureDerived :: Expr -> Text -> Expr -> Either DiffError (Map Text Expr)
pressureDerived lnZ volume p = do
  thermo <- deriveThermo lnZ
  dpdv <- fmap canon (diff volume p)
  let v = Sym volume
      pv = Mul [p, v]
      state = [("g", Add [dF thermo, pv]), ("h", Add [dU thermo, pv])]
  response <- case dpdv of
    Num 0 -> pure []
    _ -> do
      dpdb <- diff beta p
      -- dP/dT = -beta^2 dP/dbeta, C_P = C_V - T (dP/dT)^2 / (dP/dV).
      let kappa = Mul [Num (-1), Pow (Mul [v, dpdv]) (Num (-1))]
          cp = Add [dCv thermo, Mul [Num (-1), Pow (Sym beta) (Num 3), Pow dpdb (Num 2), Pow dpdv (Num (-1))]]
      pure [("kappa_t", kappa), ("cp", cp)]
  pure (Map.fromList [(key, canon expr) | (key, expr) <- state <> response])
