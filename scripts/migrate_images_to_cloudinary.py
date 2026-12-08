

from pathlib import Path

import cloudinary.api
import cloudinary.uploader

from django.conf import settings
from juegos.models import Game


def migrate_images(dry_run=True):
    games = (
        Game.objects
        .exclude(image__isnull=True)
        .exclude(image="")
    )

    image_paths = sorted({
        game.image.name
        for game in games
    })

    uploaded = 0
    skipped = 0
    errors = []

    print(f"Imágenes únicas encontradas: {len(image_paths)}")
    print(f"Modo de prueba: {dry_run}\n")

    for image_path in image_paths:
        local_path = Path(settings.MEDIA_ROOT) / image_path

        if not local_path.is_file():
            errors.append(f"Archivo local inexistente: {image_path}")
            continue

        public_id = "media/" + image_path.rsplit(".", 1)[0]

        try:
            cloudinary.api.resource(
                public_id,
                resource_type="image",
            )

            skipped += 1
            print(f"[EXISTE] {image_path}")

        except Exception as error:
            if not isinstance(error, cloudinary.exceptions.NotFound):
                errors.append(f"Error consultando {image_path}: {error}")
                continue

            if dry_run:
                print(f"[PENDIENTE DE SUBIR] {image_path}")
                continue

            try:
                cloudinary.uploader.upload(
                    str(local_path),
                    public_id=public_id,
                    overwrite=False,
                    resource_type="image",
                )

                uploaded += 1
                print(f"[SUBIDA] {image_path}")

            except Exception as upload_error:
                errors.append(
                    f"Error subiendo {image_path}: {upload_error}"
                )

    print("\n--- RESUMEN ---")
    print(f"Imágenes únicas: {len(image_paths)}")
    print(f"Subidas nuevas: {uploaded}")
    print(f"Ya existentes: {skipped}")
    print(f"Errores: {len(errors)}")

    if errors:
        print("\nDetalles de los errores:")
        for error in errors:
            print(error)


if __name__ == "__main__":
    migrate_images(dry_run=True)


