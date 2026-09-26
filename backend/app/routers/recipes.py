"""Nutrient recipes: a site's mixes, scaled to the litres being mixed."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Dosing, Recipe, RecipeItem, StockItem, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404
from .dosings import deduct_from_stock

router = APIRouter(prefix="/api/v1/sites/{site_id}/recipes", tags=["recipes"])

Unit = Literal["ml", "l", "g", "kg"]


class ItemIn(BaseModel):
    """A product and how much goes into 10 litres of water."""
    product: str = Field(min_length=1, max_length=64)
    per_10_litres: float = Field(gt=0, le=10_000)
    unit: Unit = "ml"


class RecipeIn(BaseModel):
    """A mix, with its products in the order they go in."""
    name: str = Field(min_length=1, max_length=64)
    items: list[ItemIn] = Field(min_length=1, max_length=12)
    notes: str | None = Field(None, max_length=500)


class ItemOut(ItemIn):
    """A product in a saved recipe."""
    model_config = ConfigDict(from_attributes=True)


class RecipeOut(BaseModel):
    """A saved recipe."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    notes: str | None
    items: list[ItemOut]


@router.get("", response_model=list[RecipeOut])
def list_recipes(site_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    """The site's recipes by name."""
    get_site_or_404(db, site_id, user)
    return db.scalars(select(Recipe).where(Recipe.site_id == site_id).order_by(Recipe.name)).all()


@router.post("", response_model=RecipeOut, status_code=201)
def save_recipe(site_id: str, body: RecipeIn, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Save a mix for the site."""
    site = get_site_or_404(db, site_id, user)
    if db.scalar(select(Recipe.id).where(Recipe.site_id == site.id, Recipe.name == body.name)):
        raise HTTPException(409, "This site already has a recipe with that name")
    recipe = Recipe(site_id=site.id, name=body.name, notes=body.notes,
                    items=[RecipeItem(position=i, **item.model_dump())
                           for i, item in enumerate(body.items)])
    db.add(recipe)
    db.commit()
    return recipe


def _recipe_or_404(db: Session, site_id: str, recipe_id: str, user: User) -> Recipe:
    """A recipe of the site, or 404."""
    get_site_or_404(db, site_id, user)
    recipe = db.get(Recipe, recipe_id)
    if recipe is None or recipe.site_id != site_id:
        raise HTTPException(404, "Recipe not found")
    return recipe


@router.delete("/{recipe_id}", status_code=204)
def delete_recipe(site_id: str, recipe_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Remove a recipe. Doses already logged from it stay in the dosing log."""
    db.delete(_recipe_or_404(db, site_id, recipe_id, user))
    db.commit()


class DoseOut(BaseModel):
    """How much of a product to add, and whether the site's stock covers it.
    `in_stock` is null when the product is not stocked under that name and unit."""
    product: str
    amount: float
    unit: str
    in_stock: float | None = None
    enough: bool | None = None


def _scaled(recipe: Recipe, litres: float) -> list[DoseOut]:
    """The recipe's products scaled from 10 litres to `litres`, in the order they go in."""
    return [DoseOut(product=i.product, amount=round(i.per_10_litres * litres / 10, 1),
                    unit=i.unit) for i in recipe.items]


@router.get("/{recipe_id}/mix", response_model=list[DoseOut])
def preview_mix(site_id: str, recipe_id: str, litres: float = Query(gt=0, le=100_000),
                db: Session = Depends(get_db), user: User = Depends(current_user)):
    """What to add to `litres` of water. Nothing is logged."""
    doses = _scaled(_recipe_or_404(db, site_id, recipe_id, user), litres)
    stock = {(s.name, s.unit): s.quantity for s in db.scalars(
        select(StockItem).where(StockItem.site_id == site_id))}
    for d in doses:
        d.in_stock = stock.get((d.product, d.unit))
        d.enough = None if d.in_stock is None else d.in_stock >= d.amount
    return doses


class MixIn(BaseModel):
    """Water being mixed."""
    litres: float = Field(gt=0, le=100_000)


@router.post("/{recipe_id}/mix", response_model=list[DoseOut], status_code=201)
def mix(site_id: str, recipe_id: str, body: MixIn, db: Session = Depends(get_db),
        user: User = Depends(current_user)):
    """Log the recipe's doses for `litres` of water in the dosing log, taking them off stock."""
    recipe = _recipe_or_404(db, site_id, recipe_id, user)
    doses = _scaled(recipe, body.litres)
    now = utcnow()
    for d in doses:
        dosing = Dosing(site_id=site_id, recorded_by=user.id, product=d.product,
                        amount=d.amount, unit=d.unit, dosed_at=now,
                        notes=f"{recipe.name}, {body.litres:g} L")
        db.add(dosing)
        deduct_from_stock(db, site_id, dosing)
    audit.log(db, user.username, "recipe_mixed", f"{recipe.name}: {body.litres:g} L", site_id)
    db.commit()
    return doses
