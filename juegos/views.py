from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, render
from django.contrib.auth.decorators import login_required
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.generics import ListAPIView
from django_filters.rest_framework import DjangoFilterBackend
from django.utils.translation import gettext_lazy as _
from django.core.paginator import Paginator
from django.db import connection

from .models import (
    Juego,
    Mechanic,
    PerfilUsuario,
    SesionJuegoPropuesto,
    SesionSugerencia,
)
# este ultimo añadido por daniela para configurar la paginación
from .filters import GameFilter, JuegoFilter
from .models import Category, Game, LibraryGame, Order, OrderLine, Wishlist
from .serializers import GameSerializer, JuegoSerializer
from .pagination import GamePagination, JuegoPagination

from .forms import (
    EDAD_FILTRO_MAYOR_DE_18,
    EDAD_MAYOR_DE_18,
    SugerenciaForm,
)

from django.shortcuts import render
from .models import (
    Game,
    Category,
    LibraryGame,
)
from .recommendations import build_personalised_recommendations
from recommendations.models import RecommendationFeedback


class GameListView(ListAPIView):
    queryset = Game.objects.all().order_by("id")
    serializer_class = GameSerializer
    pagination_class = GamePagination
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = GameFilter
    search_fields = [
        "title",
        "title_en",
        "title_ca",
        "title_it",
        "description",
        "categories__name",
        "mechanics__name",
    ]
    ordering_fields = ["id", "title", "price", "difficulty", "duration_minutes"]
    ordering = ["id"]


JuegoListView = GameListView


def game_detail(request, game_id):
    game = get_object_or_404(
        Game.objects.prefetch_related("categories", "mechanics"),
        pk=game_id,
    )
    library_entry = None
    is_in_wishlist = False
    dislikes_game = False
    if request.user.is_authenticated:
        library_entry = LibraryGame.objects.filter(
            user_profile__user=request.user,
            game=game,
        ).first()
        if library_entry is None:
            is_in_wishlist = Wishlist.objects.filter(
                user_profile__user=request.user,
                game=game,
            ).exists()
        dislikes_game = RecommendationFeedback.objects.filter(
            user=request.user,
            game=game,
        ).exists()

    return render(
        request,
        "juegos/game_detail.html",
        {
            "game": game,
            "is_in_library": library_entry is not None,
            "is_favorite": library_entry.favorite if library_entry else False,
            "is_in_wishlist": is_in_wishlist,
            "dislikes_game": dislikes_game,
        },
    )


def game_shop(request, game_id):
    game = get_object_or_404(Game, pk=game_id)
    return render(request, "juegos/game_shop.html", {"game": game})


def home(request):
    query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category")
    price_min = request.GET.get("price_min")
    price_max = request.GET.get("price_max")
    game_format = request.GET.get("format", "").strip()
    sort_by = request.GET.get("sort", "title")
    sort_options = (
        ("title", _("Orden alfabético")),
        ("best_selling", _("Más vendidos")),
        ("price_asc", _("Precio: menor a mayor")),
        ("price_desc", _("Precio: mayor a menor")),
        ("favorites", _("Más favoritos")),
        ("shortest", _("Partidas más cortas")),
    )
    if sort_by not in {value for value, _ in sort_options}:
        sort_by = "title"

    games = Game.objects.all()

    if query:
        games = games.filter(
            Q(title__icontains=query)
            | Q(title_en__icontains=query)
            | Q(title_ca__icontains=query)
            | Q(title_it__icontains=query)
            | Q(description__icontains=query)
            | Q(categories__name__icontains=query)
            | Q(mechanics__name__icontains=query)
        ).distinct()

    if category_id:
        games = games.filter(categories__id=category_id).distinct()

    if price_min:
        try:
            games = games.filter(price__gte=float(price_min))
        except ValueError:
            pass

    if price_max:
        try:
            games = games.filter(price__lte=float(price_max))
        except ValueError:
            pass

    if game_format == "mesa":
        games = games.filter(is_online=False)
    elif game_format == "online":
        games = games.filter(is_online=True)

    if sort_by == "best_selling":
        sales = (
            OrderLine.objects
            .filter(
                game_id=OuterRef("pk"),
                order__status__in=(Order.Status.PAID, Order.Status.SHIPPED),
            )
            .order_by()
            .values("game_id")
            .annotate(total=Sum("quantity"))
            .values("total")
        )
        games = games.annotate(
            sales_count=Coalesce(
                Subquery(sales, output_field=IntegerField()),
                Value(0),
            )
        ).order_by("-sales_count", "title")
    elif sort_by == "price_asc":
        games = games.order_by("price", "title")
    elif sort_by == "price_desc":
        games = games.order_by("-price", "title")
    elif sort_by == "favorites":
        games = games.annotate(
            favorite_count=Count(
                "libraries",
                filter=Q(libraries__favorite=True),
                distinct=True,
            )
        ).order_by("-favorite_count", "title")
    elif sort_by == "shortest":
        games = games.order_by("duration_minutes", "title")
    else:
        games = games.order_by("title")

        print("LUDIX DEBUG - Total en DB:", Game.objects.count(), flush=True)
        print("LUDIX DEBUG - Juegos para mostrar:", games.count(), flush=True)
        print("LUDIX DEBUG - DB_HOST:", connection.settings_dict["HOST"], flush=True)

    paginator = Paginator(games, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    games = page_obj.object_list

    library_game_ids = set()
    favorite_game_ids = set()
    wishlist_game_ids = set()
    if request.user.is_authenticated:
        library_entries = list(
            LibraryGame.objects.filter(
                user_profile__user=request.user,
                game_id__in=[game.id for game in games],
            ).values_list("game_id", "favorite")
        )
        library_game_ids = {game_id for game_id, _ in library_entries}
        favorite_game_ids = {
            game_id for game_id, favorite in library_entries if favorite
        }
        wishlist_game_ids = set(
            Wishlist.objects.filter(
                user_profile__user=request.user,
                game_id__in=[game.id for game in games],
            ).values_list("game_id", flat=True)
        )
    
    recomendados = (
        personalised_recommendations(request)
        if request.user.is_authenticated
        else Game.objects.none()
    )
    
    return render(
        request,
        "home.html",
        {
            "query": query,
            "games": games,
            "page_obj": page_obj,
            "recomendados": recomendados,
            "library_game_ids": library_game_ids,
            "favorite_game_ids": favorite_game_ids,
            "wishlist_game_ids": wishlist_game_ids,
            "categories": Category.objects.order_by("name"),
            "selected_category": category_id,
            "price_min": price_min,
            "price_max": price_max,
            "selected_format": game_format,
            "selected_sort": sort_by,
            "sort_options": sort_options,
        },
    )
  
@login_required
def sugerencia_view(request):
    form = SugerenciaForm(
        request.POST if request.method == "POST" else None
    )
    enviado = False
    recomendaciones = []
    suggestion_session = None
    library_game_ids = set()
    wishlist_game_ids = set()

    if request.method == "POST" and form.is_valid():
        perfil, _ = PerfilUsuario.objects.get_or_create(user=request.user)
        criterios = form.cleaned_data
        duracion_preferencia = criterios["duracion_preferencia"]
        if duracion_preferencia == "min120":
            min_duration = 120
            max_duration = None
        elif duracion_preferencia:
            min_duration = None
            max_duration = int(duracion_preferencia[3:])
        else:
            min_duration = None
            max_duration = None

        session = SesionSugerencia.objects.create(
            host=perfil,
            suggestion_type=criterios["tipo_sugerencia"],
            player_count=criterios["num_jugadores"],
            edad_minima_participante=criterios[
                "edad_minima_participante"
            ],
            dificultad_preferida=criterios["dificultad_preferida"],
            max_duration=max_duration,
            min_duration=min_duration,
            tematica=criterios["tematica"],
        )
        suggestion_session = session

        juegos = Juego.objects.filter(
            min_players__lte=criterios["num_jugadores"],
            max_players__gte=criterios["num_jugadores"],
        )
        if min_duration is not None:
            juegos = juegos.filter(duration_minutes__gte=min_duration)
        elif max_duration is not None:
            juegos = juegos.filter(duration_minutes__lte=max_duration)

        edad_participante = criterios["edad_minima_participante"]
        if edad_participante is not None:
            if edad_participante == EDAD_MAYOR_DE_18:
                edad_participante = EDAD_FILTRO_MAYOR_DE_18
            juegos = juegos.filter(min_age__lte=edad_participante)

        if (
            criterios["tipo_sugerencia"]
            == SesionSugerencia.SuggestionType.LIBRARY
        ):
            juegos = juegos.filter(libraries__user_profile=perfil)
        else:
            juegos = juegos.exclude(
                id__in=LibraryGame.objects.filter(
                    user_profile=perfil,
                ).values_list("game_id", flat=True)
            )

        if criterios["tematica"]:
            juegos = juegos.filter(categories=criterios["tematica"])

        candidatos = list(juegos.distinct())
        candidatos.sort(
            key=lambda juego: (
                (
                    abs(
                        juego.difficulty
                        - criterios["dificultad_preferida"]
                    )
                    if criterios["dificultad_preferida"] is not None
                    else 0
                ),
                juego.duration_minutes,
                juego.title.lower(),
            )
        )
        recomendaciones = candidatos[:4]

        SesionJuegoPropuesto.objects.bulk_create(
            [
                SesionJuegoPropuesto(session=session, game=game)
                for game in recomendaciones
            ]
        )
        enviado = True
    elif request.method == "GET" and request.GET.get("session"):
        suggestion_session = get_object_or_404(
            SesionSugerencia.objects.filter(host__user=request.user),
            pk=request.GET["session"],
        )
        propuestas = suggestion_session.proposed_games.select_related(
            "game"
        ).order_by("id")
        if (
            suggestion_session.suggestion_type
            == SesionSugerencia.SuggestionType.PURCHASE
        ):
            propuestas = propuestas.exclude(
                game__libraries__user_profile__user=request.user
            )
        recomendaciones = [proposal.game for proposal in propuestas]
        if suggestion_session.min_duration is not None:
            duracion_preferencia = "min120"
        elif suggestion_session.max_duration in (15, 30, 60, 120):
            duracion_preferencia = (
                f"max{suggestion_session.max_duration}"
            )
        else:
            duracion_preferencia = ""

        age_choices = (3, 6, 10, 14, EDAD_MAYOR_DE_18)
        if suggestion_session.edad_minima_participante is None:
            edad_inicial = ""
        else:
            edad_inicial = min(
                age_choices,
                key=lambda age: abs(
                    age - suggestion_session.edad_minima_participante
                ),
            )

        difficulty_choices = (1, 2, 3, 4, 5)
        if suggestion_session.dificultad_preferida is None:
            dificultad_inicial = ""
        else:
            dificultad_inicial = min(
                difficulty_choices,
                key=lambda difficulty: abs(
                    difficulty
                    - suggestion_session.dificultad_preferida
                ),
            )

        form = SugerenciaForm(
            initial={
                "tipo_sugerencia": suggestion_session.suggestion_type,
                "num_jugadores": suggestion_session.player_count,
                "duracion_preferencia": duracion_preferencia,
                "edad_minima_participante": edad_inicial,
                "dificultad_preferida": dificultad_inicial,
                "tematica": suggestion_session.tematica_id,
            }
        )
        enviado = True

    if recomendaciones:
        recommended_game_ids = [game.id for game in recomendaciones]
        library_game_ids = set(
            LibraryGame.objects.filter(
                user_profile__user=request.user,
                game_id__in=recommended_game_ids,
            ).values_list("game_id", flat=True)
        )
        wishlist_game_ids = set(
            Wishlist.objects.filter(
                user_profile__user=request.user,
                game_id__in=recommended_game_ids,
            ).values_list("game_id", flat=True)
        )

    return render(
        request,
        "juegos/sugerencia_form.html",
        {
            "form": form,
            "enviado": enviado,
            "recomendaciones": recomendaciones,
            "suggestion_session": suggestion_session,
            "library_game_ids": library_game_ids,
            "wishlist_game_ids": wishlist_game_ids,
            "edad_mayor_de_18": EDAD_MAYOR_DE_18,
        },
    )

@login_required
def personalised_recommendations(request):
    return build_personalised_recommendations(request.user)