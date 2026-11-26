"""
Optional MobileNetV2 Transfer Learning Training Script for CleanTrack.

Expected dataset layout:
dataset/
  train/
    clean/
    litter/
    overflowing_bin/
    garbage_dump/
  val/
    clean/
    litter/
    overflowing_bin/
    garbage_dump/

Run:
    python ai/train_model.py --data_dir ./dataset --epochs 10
Produces:
    ai/cleantrack_model.keras
"""
import argparse
import os
import tensorflow as tf  # type: ignore
from ai.classify import CLASSES, DEFAULT_MODEL_PATH


def build_model(num_classes: int = 4) -> tf.keras.Model:
    base_model = tf.keras.applications.MobileNetV2(
        input_shape=(224, 224, 3),
        include_top=False,
        weights="imagenet",
    )
    base_model.trainable = False

    inputs = tf.keras.Input(shape=(224, 224, 3))
    x = base_model(inputs, training=False)
    x = tf.keras.layers.GlobalAveragePooling2D()(x)
    x = tf.keras.layers.Dropout(0.25)(x)
    outputs = tf.keras.layers.Dense(num_classes, activation="softmax")(x)
    model = tf.keras.Model(inputs, outputs)
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=1e-4),
        loss="categorical_crossentropy",
        metrics=["accuracy"],
    )
    return model


def train(data_dir: str, epochs: int = 10, batch_size: int = 32, output_path: str = DEFAULT_MODEL_PATH):
    rescale = tf.keras.layers.Rescaling(1.0 / 127.5, offset=-1.0)
    train_ds = tf.keras.utils.image_dataset_from_directory(
        os.path.join(data_dir, "train"),
        label_mode="categorical",
        class_names=CLASSES,
        image_size=(224, 224),
        batch_size=batch_size,
    ).map(lambda x, y: (rescale(x), y))

    val_ds = tf.keras.utils.image_dataset_from_directory(
        os.path.join(data_dir, "val"),
        label_mode="categorical",
        class_names=CLASSES,
        image_size=(224, 224),
        batch_size=batch_size,
    ).map(lambda x, y: (rescale(x), y))

    model = build_model(num_classes=len(CLASSES))
    model.fit(train_ds, validation_data=val_ds, epochs=epochs)
    model.save(output_path)
    print(f"Saved trained CleanTrack model to {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train CleanTrack MobileNetV2 classifier")
    parser.add_argument("--data_dir", required=True, help="Path to train/val dataset directory")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch_size", type=int, default=32)
    args = parser.parse_args()
    train(args.data_dir, epochs=args.epochs, batch_size=args.batch_size)
