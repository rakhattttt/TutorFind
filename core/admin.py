from django.contrib import admin

from .models import Message, Notification, Review, Role, Session, Subject, TutorProfile, User

for m in (Role, User, Subject, TutorProfile, Session, Review, Message, Notification):
    admin.site.register(m)
