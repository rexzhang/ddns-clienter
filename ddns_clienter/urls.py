"""ddns_clienter URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

import django_eventstream
from django.conf import settings
from django.urls import URLPattern, URLResolver, include, path
from django_vises.deploy.deploy_stage import DeployStage

from ddns_clienter.core.views import views
from ddns_clienter.core.views.api import api

urlpatterns: list[URLPattern | URLResolver] = [
    path("api/", api.urls),
    path("sse", include(django_eventstream.urls), {"channels": ["root"]}),
    path("events/page", views.home_events_page, name="events_page"),
    path("", views.HomeView.as_view(), name="home"),
    path(
        "trouble_shooting",
        views.TroubleShootingView.as_view(),
        name="trouble_shooting",
    ),
]


match settings.EV.DEPLOY_STAGE:
    case DeployStage.LOCAL:
        urlpatterns += [
            path("add_more_event", views.add_more_event),
            path("send_reload_event", views.send_reload_event),
        ]

        from debug_toolbar.toolbar import debug_toolbar_urls

        urlpatterns += [
            path("__reload__/", include("django_browser_reload.urls")),
        ] + debug_toolbar_urls()
