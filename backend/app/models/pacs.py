from sqlalchemy import Column, Integer, String, Text
from app.core.database import Base


class PACSConfig(Base):
    __tablename__ = 'pacs_config'
    id = Column(Integer, primary_key=True, default=1)
    name = Column(String(100), nullable=False)
    dicomweb_url = Column(String(500), nullable=False)
    auth_type = Column(String(10), nullable=False, default='none')
    username = Column(String(200), nullable=True)
    encrypted_secret = Column(Text, nullable=True)
